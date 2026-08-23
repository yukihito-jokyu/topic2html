package main

import (
	"context"
	"errors"
	"io"
	"net/http"
	"os"
	"time"

	"github.com/jackc/pgx/v5/pgxpool"
	"github.com/joho/godotenv"
	"github.com/yukihito-jokyu/topic2html/backend/apperr"
	ginadapter "github.com/yukihito-jokyu/topic2html/backend/handler/gin"
	"github.com/yukihito-jokyu/topic2html/backend/observability"
	"github.com/yukihito-jokyu/topic2html/backend/repository/codex"
	"github.com/yukihito-jokyu/topic2html/backend/repository/google"
	"github.com/yukihito-jokyu/topic2html/backend/repository/postgres"
	"github.com/yukihito-jokyu/topic2html/backend/repository/security"
	usecaseauth "github.com/yukihito-jokyu/topic2html/backend/usecase/auth"
	usecasegeneration "github.com/yukihito-jokyu/topic2html/backend/usecase/generation"
)

var (
	lookupEnvironment                              = os.LookupEnv
	listenAndServe                                 = (*http.Server).ListenAndServe
	listenAndServeTLS                              = (*http.Server).ListenAndServeTLS
	serverLogWriter                      io.Writer = os.Stderr
	exitProcess                                    = os.Exit
	loadDotEnvFile                                 = defaultLoadDotEnvFile
	loadEnvironment                                = loadEnvironmentFile
	runServer                                      = run
	codexAuthenticationReconcileInterval           = 30 * time.Second
)

type dependencies struct {
	newPool                       func(context.Context, string) (*pgxpool.Pool, error)
	closePool                     func(*pgxpool.Pool)
	newProtection                 func(string) (*security.Service, error)
	newService                    func(usecaseauth.Dependencies, string, string) (*usecaseauth.Service, error)
	newGenerationService          func(usecasegeneration.Store, codex.ClientConfig) (*usecasegeneration.Service, error)
	newCodexAuthenticationService func(usecaseauth.CodexAuthenticationBroker, usecaseauth.AuthenticationAuditStore) (*usecaseauth.CodexAuthenticationService, error)
	verifyBroker                  func(context.Context, codex.ClientConfig) error
}

func productionDependencies() dependencies {
	return dependencies{
		newPool:       pgxpool.New,
		closePool:     (*pgxpool.Pool).Close,
		newProtection: security.New,
		newService:    usecaseauth.NewService,
		newGenerationService: func(store usecasegeneration.Store, brokerConfig codex.ClientConfig) (*usecasegeneration.Service, error) {
			brokerClient, err := codex.NewClient(brokerConfig)
			if err != nil {
				return nil, err
			}
			return usecasegeneration.NewService(usecasegeneration.Dependencies{
				Store: store,
				Executor: usecasegeneration.ExecutorFunc(func(ctx context.Context, prompt string) usecasegeneration.ExecutionResult {
					result := brokerClient.Execute(ctx, prompt)
					return usecasegeneration.ExecutionResult{
						HTML:                result.HTML,
						ShutdownRejected:    result.ShutdownRejected,
						ShutdownInterrupted: result.ShutdownInterrupted,
						Unavailable:         result.Unavailable,
					}
				}),
				Versions: versionSource(),
				Clock:    usecasegeneration.SystemClock{},
			})
		},
		newCodexAuthenticationService: usecaseauth.NewCodexAuthenticationService,
		verifyBroker:                  brokerVerifier(),
	}
}

func main() {
	start()
}

func start() {
	if err := loadEnvironment(); err != nil {
		observability.NewLogger(serverLogWriter).Error(context.Background(), "server.start.failed", err)
		exitProcess(1)

		return
	}
	if err := runServer(lookupEnvironment, listenAndServe); err != nil {
		observability.NewLogger(serverLogWriter).Error(context.Background(), "server.start.failed", err)
		exitProcess(1)
	}
}

func loadDotEnv(loadFile func(string) error) error {
	for _, filename := range []string{"../.env", ".env"} {
		err := loadFile(filename)
		if err == nil {
			return nil
		}
		if !errors.Is(err, os.ErrNotExist) {
			return err
		}
	}

	return nil
}

func loadEnvironmentFile() error {
	return loadDotEnv(loadDotEnvFile)
}

func defaultLoadDotEnvFile(filename string) error {
	return godotenv.Load(filename)
}

func run(lookup LookupEnv, serve func(*http.Server) error) error {
	return runWithDependencies(lookup, serve, productionDependencies())
}

func runWithDependencies(lookup LookupEnv, serve func(*http.Server) error, dependencies dependencies) error {
	config, err := loadConfig(lookup)
	if err != nil {
		return apperr.NewInvalidConfiguration(configurationKey(err))
	}
	if err := dependencies.verifyBroker(context.Background(), config.brokerClientConfig()); err != nil {
		return apperr.New(apperr.CodeUnavailable)
	}
	database, err := dependencies.newPool(context.Background(), config.DatabaseURL)
	if err != nil {
		return apperr.New(apperr.CodeUnavailable)
	}
	defer dependencies.closePool(database)
	protectedRecords := postgres.NewStore(database)
	protection, err := dependencies.newProtection(config.ProtectionKey)
	if err != nil {
		return apperr.New(apperr.CodeUnavailable)
	}
	provider := google.NewProvider(google.NewClient(nil), google.ProviderConfig{
		ClientID:          config.GoogleClientID,
		ClientSecret:      config.GoogleSecret,
		RedirectURI:       config.OAuthCallbackURI,
		DiscoveryEndpoint: config.GoogleDiscoveryEndpoint,
	})
	logger := observability.NewLogger(os.Stderr)
	service, err := dependencies.newService(usecaseauth.Dependencies{
		Store:    protectedRecords,
		Provider: provider,
		Security: protection,
		Clock:    usecaseauth.SystemClock{},
		Logger:   logger,
	}, config.TrustedAppOrigin, config.AllowedEmail)
	if err != nil {
		return err
	}
	generationService, err := dependencies.newGenerationService(protectedRecords, config.brokerClientConfig())
	if err != nil {
		return apperr.New(apperr.CodeUnavailable)
	}
	brokerClient, err := codex.NewClient(config.brokerClientConfig())
	if err != nil {
		return apperr.New(apperr.CodeUnavailable)
	}
	codexAuthenticationService, err := dependencies.newCodexAuthenticationService(codexAuthenticationAdapter{client: brokerClient}, protectedRecords)
	if err != nil {
		return apperr.New(apperr.CodeUnavailable)
	}
	reconcileContext, stopReconcile := context.WithCancel(context.Background())
	defer stopReconcile()
	go reconcileCodexAuthentication(reconcileContext, codexAuthenticationService)
	apiRouter := ginadapter.NewRouterWithGenerationAndCodexAuthentication(service, service, generationService, codexAuthenticationService, logger)
	server := &http.Server{
		Addr:              config.HTTPAddress,
		Handler:           ginadapter.NewTrustedAppHandler(apiRouter, staticAssets(config.StaticAssetDirectory)),
		ReadHeaderTimeout: 5 * time.Second,
	}
	if err := serveConfigured(server, config, serve); err != nil && !errors.Is(err, http.ErrServerClosed) {
		return apperr.New(apperr.CodeUnavailable)
	}

	return nil
}

func staticAssets(directory string) http.FileSystem {
	if directory == "" {
		return nil
	}

	return http.Dir(directory)
}

func serveConfigured(server *http.Server, config Config, serve func(*http.Server) error) error {
	if config.TLSCertificateRef != "" {
		return listenAndServeTLS(server, config.TLSCertificateRef, config.TLSPrivateKeyRef)
	}

	return serve(server)
}

// reconcileCodexAuthentication は画面のpollに依存せず終端監査outboxを回復します。
func reconcileCodexAuthentication(ctx context.Context, service *usecaseauth.CodexAuthenticationService) {
	if service == nil {
		return
	}
	service.Reconcile(ctx)
	ticker := time.NewTicker(codexAuthenticationReconcileInterval)
	defer ticker.Stop()
	for {
		select {
		case <-ctx.Done():
			return
		case <-ticker.C:
			service.Reconcile(ctx)
		}
	}
}
