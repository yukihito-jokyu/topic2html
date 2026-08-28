package main

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
)

type candidate struct {
	Name              string
	Model             string
	Version           string
	Binary            string
	DefaultMaxRetries string
	RequestMaxRetries bool
}

type run struct {
	Candidate             string         `json:"candidate"`
	Model                 string         `json:"model"`
	GeneratedSourceSHA256 string         `json:"generated_source_sha256"`
	Observation           map[string]any `json:"observation"`
}

type comparison struct {
	BaseProbeSHA256 string   `json:"base_probe_sha256"`
	ComparisonOmits []string `json:"comparison_omits"`
	Runs            []run    `json:"runs"`
}

func digest(value []byte) string {
	sum := sha256.Sum256(value)
	return "sha256:" + hex.EncodeToString(sum[:])
}

func mustReplace(source string, old string, replacement string) string {
	if !strings.Contains(source, old) {
		panic("base probe fragment not found: " + old)
	}
	return strings.ReplaceAll(source, old, replacement)
}

func generate(base string, value candidate) string {
	generated := base
	generated = mustReplace(generated, `ProviderModel                 string `+"`"+`json:"provider_model"`+"`", `ProviderModel                 string `+"`"+`json:"provider_model"`+"`"+`
	ProviderMaxTokens             int    `+"`"+`json:"provider_max_tokens"`+"`"+`
	ThinkingPresent               bool   `+"`"+`json:"thinking_present"`+"`"+`
	ToolsPresent                  bool   `+"`"+`json:"tools_present"`+"`"+`
	ResponseFormatPresent         bool   `+"`"+`json:"response_format_present"`+"`"+`
	MaxRetriesPresent             bool   `+"`"+`json:"provider_max_retries_present"`+"`")
	generated = mustReplace(generated, "\tmodel                string\n", "\tmodel                string\n\tmaxTokens            int\n\tthinkingPresent      bool\n\ttoolsPresent         bool\n\tresponseFormatPresent bool\n\tmaxRetriesPresent    bool\n")
	generated = mustReplace(generated, "\t\tmodel, _ := request[\"model\"].(string)\n", "\t\tmodel, _ := request[\"model\"].(string)\n\t\tmaxTokensFloat, _ := request[\"max_tokens\"].(float64)\n\t\t_, thinkingPresent := request[\"thinking\"]\n\t\t_, toolsPresent := request[\"tools\"]\n\t\t_, responseFormatPresent := request[\"response_format\"]\n\t\t_, maxRetriesPresent := request[\"max_retries\"]\n")
	generated = mustReplace(generated, "\t\tstate.model = model\n", "\t\tstate.model = model\n\t\tstate.maxTokens = int(maxTokensFloat)\n\t\tstate.thinkingPresent = thinkingPresent\n\t\tstate.toolsPresent = toolsPresent\n\t\tstate.responseFormatPresent = responseFormatPresent\n\t\tstate.maxRetriesPresent = maxRetriesPresent\n")
	generated = mustReplace(generated, "\t\"max_tokens\": 4096,\n", "\t\"max_tokens\": 64000,\n")
	if value.RequestMaxRetries {
		generated = mustReplace(generated, "\t\"max_tokens\": 64000,\n", "\t\"max_tokens\": 64000,\n\t\"max_retries\": 0,\n")
	}
	generated = mustReplace(generated, "      model: zai/glm-5\n", "      model: "+value.Model+"\n")
	generated = mustReplace(generated, `binary := "/private/tmp/topic2html-litellm-1.94.1/bin/litellm"`, `binary := "`+value.Binary+`"`)
	generated = mustReplace(generated, `LiteLLMVersion: "1.94.1"`, `LiteLLMVersion: "`+value.Version+`"`)
	if value.DefaultMaxRetries != "" {
		generated = mustReplace(generated, "\t\t\"ZAI_API_KEY=\" + providerKey,\n", "\t\t\"ZAI_API_KEY=\" + providerKey,\n\t\t\"DEFAULT_MAX_RETRIES="+value.DefaultMaxRetries+"\",\n")
	}
	generated = mustReplace(generated, "\tresult.ProviderModel = state.model\n", "\tresult.ProviderModel = state.model\n\tresult.ProviderMaxTokens = state.maxTokens\n\tresult.ThinkingPresent = state.thinkingPresent\n\tresult.ToolsPresent = state.toolsPresent\n\tresult.ResponseFormatPresent = state.responseFormatPresent\n\tresult.MaxRetriesPresent = state.maxRetriesPresent\n")
	return generated
}

func main() {
	basePath := "technical-discovery/TD-FEAT-002-003/probe/proxy_probe.go"
	base, err := os.ReadFile(basePath)
	if err != nil {
		panic(err)
	}
	candidates := []candidate{
		{
			Name:    "B",
			Model:   "zai/glm-5",
			Version: "1.97.0",
			Binary:  "/private/tmp/topic2html-litellm-1.97.0/bin/litellm",
		},
		{
			Name:    "C",
			Model:   "zai/glm-5.1",
			Version: "1.97.0",
			Binary:  "/private/tmp/topic2html-litellm-1.97.0/bin/litellm",
		},
		{
			Name:              "B-default-max-retries-0",
			Model:             "zai/glm-5",
			Version:           "1.97.0",
			Binary:            "/private/tmp/topic2html-litellm-1.97.0/bin/litellm",
			DefaultMaxRetries: "0",
		},
		{
			Name:              "B-request-max-retries-0",
			Model:             "zai/glm-5",
			Version:           "1.97.0",
			Binary:            "/private/tmp/topic2html-litellm-1.97.0/bin/litellm",
			RequestMaxRetries: true,
		},
	}
	result := comparison{
		BaseProbeSHA256: digest(base),
		ComparisonOmits: []string{
			"started_at",
			"ended_at",
			"proxy_stdout_sha256",
			"proxy_stderr_sha256",
		},
	}
	for _, value := range candidates {
		generated := []byte(generate(string(base), value))
		tempDir, err := os.MkdirTemp("", "topic2html-litellm-comparison-")
		if err != nil {
			panic(err)
		}
		probePath := filepath.Join(tempDir, "proxy_probe.go")
		if err := os.WriteFile(probePath, generated, 0o600); err != nil {
			panic(err)
		}
		command := exec.Command("go", "run", probePath)
		command.Dir = "."
		var stdout bytes.Buffer
		var stderr bytes.Buffer
		command.Stdout = &stdout
		command.Stderr = &stderr
		if err := command.Run(); err != nil {
			_ = os.RemoveAll(tempDir)
			panic(fmt.Sprintf("candidate %s failed: %v: %s", value.Name, err, stderr.String()))
		}
		var observation map[string]any
		if err := json.Unmarshal(stdout.Bytes(), &observation); err != nil {
			_ = os.RemoveAll(tempDir)
			panic(err)
		}
		for _, omitted := range result.ComparisonOmits {
			delete(observation, omitted)
		}
		result.Runs = append(result.Runs, run{
			Candidate:             value.Name,
			Model:                 value.Model,
			GeneratedSourceSHA256: digest(generated),
			Observation:           observation,
		})
		if err := os.RemoveAll(tempDir); err != nil {
			panic(err)
		}
	}
	output, err := json.MarshalIndent(result, "", "  ")
	if err != nil {
		panic(err)
	}
	fmt.Println(string(output))
}
