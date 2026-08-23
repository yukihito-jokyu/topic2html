export type GenerationContext =
	| { kind: "initial" }
	| { kind: "revision"; sourceVersionID: string; sourceSummary: string };

export type GenerationDraft = {
	instructions: string;
	topic: string;
};

export type GenerationSubmissionResult =
	| { kind: "succeeded" }
	| { kind: "failed"; status: number; errorCode: string | null };

export type ProtectedFetcher = (
	path: `/${string}`,
	init?: RequestInit,
) => Promise<Response>;
