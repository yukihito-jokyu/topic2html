package codex

import "testing"

func TestInternalTCPEndpoint(t *testing.T) {
	for _, testCase := range []struct {
		value string
		want  bool
	}{
		{value: "broker:8443", want: true},
		{value: "broker.internal:8443", want: true},
		{value: "127.0.0.1:8443"},
		{value: "localhost:8443"},
		{value: "https://broker:8443"},
		{value: "broker"},
		{value: "broker..internal:8443"},
	} {
		t.Run(testCase.value, func(t *testing.T) {
			_, err := InternalTCPEndpoint(testCase.value)
			if (err == nil) != testCase.want {
				t.Fatalf("InternalTCPEndpoint(%q) error=%v", testCase.value, err)
			}
		})
	}
}

func TestClientRejectsMissingTLSMaterial(t *testing.T) {
	if _, err := NewClient(ClientConfig{Endpoint: "broker:8443", ServerIdentity: BrokerServerIdentity}); err == nil {
		t.Fatal("NewClient() succeeded")
	}
}
