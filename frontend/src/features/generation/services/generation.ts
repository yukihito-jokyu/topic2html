import type {
	GenerationContext,
	GenerationDraft,
	GenerationSubmissionResult,
	ProtectedFetcher,
} from "@/features/generation/types";

function responseCode(value: unknown): string | null {
	if (
		typeof value === "object" &&
		value !== null &&
		"error" in value &&
		typeof value.error === "object" &&
		value.error !== null &&
		"code" in value.error &&
		typeof value.error.code === "string"
	) {
		return value.error.code;
	}
	return null;
}

export async function createGenerationRequest(
	fetchProtected: ProtectedFetcher,
	context: GenerationContext,
	draft: GenerationDraft,
): Promise<GenerationSubmissionResult> {
	const response = await fetchProtected("/admin/generation-requests", {
		method: "POST",
		headers: { "Content-Type": "application/json" },
		body: JSON.stringify(
			context.kind === "initial"
				? {
						kind: "initial",
						topic: draft.topic,
						...(draft.instructions ? { instructions: draft.instructions } : {}),
					}
				: {
						kind: "revision",
						source_version_id: context.sourceVersionID,
						instructions: draft.instructions,
					},
		),
	});

	if (response.status === 201) return { kind: "succeeded" };
	return {
		kind: "failed",
		status: response.status,
		errorCode: responseCode(await response.json().catch(() => null)),
	};
}
