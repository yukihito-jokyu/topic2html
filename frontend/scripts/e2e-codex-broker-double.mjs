import { readFile, writeFile } from "node:fs/promises";
import { createServer } from "node:tls";

const endpointFile = process.env.TOPIC2HTML_E2E_BROKER_ENDPOINT_FILE;
const certificate = process.env.TOPIC2HTML_E2E_BROKER_SERVER_CERTIFICATE_REF;
const privateKey = process.env.TOPIC2HTML_E2E_BROKER_SERVER_PRIVATE_KEY_REF;
const clientCA = process.env.TOPIC2HTML_E2E_BROKER_CLIENT_TRUST_CA_REF;
if (!endpointFile || !certificate || !privateKey || !clientCA) {
	throw new Error("Codex broker E2E mTLS configuration is required");
}

const successfulHTML =
	"<!doctype html><html><head><title>E2E</title></head><body><p>Generated</p></body></html>";
const deviceAuthorization = {
	verification_url: "https://chatgpt.com/device",
	device_user_code: "E2E-CODE",
	expires_at: "2026-08-23T00:15:00Z",
	poll_after_seconds: 5,
};
let authentication = {
	state: "reauth_required",
	attempt_id: null,
	changed_at: "2026-08-23T00:00:00Z",
};
const [certificatePEM, privateKeyPEM, clientCAPEM] = await Promise.all([
	readFile(certificate),
	readFile(privateKey),
	readFile(clientCA),
]);

const server = createServer(
	{
		cert: certificatePEM,
		key: privateKeyPEM,
		ca: clientCAPEM,
		minVersion: "TLSv1.3",
		requestCert: true,
		rejectUnauthorized: true,
	},
	(connection) => {
		console.log("Codex broker E2E test double accepted a request");
		let input = "";
		let responded = false;
		connection.setEncoding("utf8");
		function respond() {
			if (responded) return;
			responded = true;
			let prompt = "";
			let operation = "";
			try {
				const request = JSON.parse(input);
				if (typeof request.prompt === "string") prompt = request.prompt;
				if (typeof request.operation === "string")
					operation = request.operation;
			} catch {
				connection.end(JSON.stringify({ result: { unavailable: true } }));
				return;
			}
			if (operation === "availability.get") {
				connection.end(JSON.stringify({ availability: "available" }));
				return;
			}
			if (operation === "control.get_status") {
				connection.end(JSON.stringify({ authentication }));
				return;
			}
			if (operation === "control.start") {
				if (authentication.state === "authenticating") {
					connection.end(JSON.stringify({ authentication }));
					return;
				}
				authentication = {
					state: "authenticating",
					attempt_id: request.attempt_id,
					changed_at: "2026-08-23T00:00:00Z",
				};
				connection.end(
					JSON.stringify({
						authentication,
						authorization: deviceAuthorization,
					}),
				);
				return;
			}
			if (operation === "control.get_attempt") {
				connection.end(
					JSON.stringify({
						authentication:
							request.attempt_id === authentication.attempt_id
								? authentication
								: { state: "unavailable" },
					}),
				);
				return;
			}
			if (operation === "control.cancel") {
				if (request.attempt_id !== authentication.attempt_id) {
					connection.end(
						JSON.stringify({ authentication: { state: "unavailable" } }),
					);
					return;
				}
				authentication = {
					state: "reauth_required",
					attempt_id: null,
					changed_at: "2026-08-23T00:00:00Z",
				};
				connection.end(JSON.stringify({ authentication }));
				return;
			}
			if (operation === "control.reconcile") {
				connection.end(JSON.stringify({ events: [] }));
				return;
			}
			connection.end(
				JSON.stringify(
					prompt.includes("E2E generation unavailable")
						? { result: { unavailable: true } }
						: { result: { html: successfulHTML } },
				),
			);
			console.log("Codex broker E2E test double returned a result");
		}
		connection.on("data", (chunk) => {
			input += chunk;
			if (input.includes("\n")) respond();
		});
		connection.on("end", respond);
	},
);

server.listen(0, "127.0.0.1", async () => {
	const address = server.address();
	if (!address || typeof address === "string") {
		throw new Error("Codex broker E2E test double has no TCP address");
	}
	await writeFile(endpointFile, `127.0.0.1:${address.port}`);
	console.log("Codex broker E2E mTLS test double is listening");
});

async function close() {
	await new Promise((resolve) => server.close(resolve));
}

process.on("SIGINT", () => void close().then(() => process.exit(0)));
process.on("SIGTERM", () => void close().then(() => process.exit(0)));
