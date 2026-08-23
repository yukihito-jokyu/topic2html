import { AlertCircle, CircleCheck, LoaderCircle } from "lucide-react";
import { type FormEvent, useEffect, useRef, useState } from "react";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import {
	Card,
	CardContent,
	CardDescription,
	CardHeader,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useAdminAuth } from "@/features/admin-auth/hooks/useAdminAuth";
import { createGenerationRequest } from "@/features/generation/services/generation";
import type { GenerationContext } from "@/features/generation/types";

type Outcome = "ready" | "submitting" | "succeeded" | "failed";

function failureMessage(status: number, code: string | null): string {
	if (status === 409 || code === "source_version_not_available") {
		return "修正元を利用できません。元の版を確認して、もう一度お試しください。";
	}
	if (status === 422 || code === "generation_failed") {
		return "生成を完了できませんでした。新しい要求としてもう一度お試しください。";
	}
	if (status === 401 || status === 403 || status === 503) {
		return "認証または接続状態を確認して、もう一度お試しください。";
	}

	return "入力を確認して、もう一度お試しください。";
}

export function GenerationScreen({
	context = { kind: "initial" },
}: {
	context?: GenerationContext;
}) {
	const { fetchProtected, state } = useAdminAuth();
	const [topic, setTopic] = useState("");
	const [instructions, setInstructions] = useState("");
	const [outcome, setOutcome] = useState<Outcome>("ready");
	const [message, setMessage] = useState<string | null>(null);
	const topicRef = useRef<HTMLInputElement>(null);
	const instructionsRef = useRef<HTMLTextAreaElement>(null);
	const progressRef = useRef<HTMLParagraphElement>(null);
	const isAuthenticated = state.kind === "authenticated";

	useEffect(() => {
		if (outcome === "submitting") progressRef.current?.focus();
	}, [outcome]);

	async function submit(event: FormEvent<HTMLFormElement>) {
		event.preventDefault();
		if (context.kind === "initial" && !topic.trim()) {
			setMessage("題材を入力してください。");
			topicRef.current?.focus();
			return;
		}
		if (context.kind === "revision" && !instructions.trim()) {
			setMessage("修正内容を入力してください。");
			instructionsRef.current?.focus();
			return;
		}
		setOutcome("submitting");
		setMessage(null);
		try {
			const result = await createGenerationRequest(fetchProtected, context, {
				topic: topic.trim(),
				instructions: instructions.trim(),
			});
			if (result.kind === "succeeded") {
				setOutcome("succeeded");
				setMessage(
					"HTMLとして検証できた候補を保存しました。候補本文はこの画面には表示しません。",
				);
				return;
			}
			setOutcome("failed");
			setMessage(failureMessage(result.status, result.errorCode));
		} catch {
			setOutcome("failed");
			setMessage(
				"通信を完了できませんでした。認証状態を確認して、もう一度お試しください。",
			);
		}
	}

	if (!isAuthenticated) return null;
	const busy = outcome === "submitting";
	return (
		<main className="mx-auto w-full max-w-2xl p-4 sm:p-8">
			<Card>
				<CardHeader>
					<h1 className="text-lg font-semibold leading-none tracking-tight">
						{context.kind === "initial"
							? "解説HTMLを生成"
							: "解説HTMLを修正生成"}
					</h1>
					<CardDescription>
						HTMLとして検証できた結果だけが候補として保存されます。生成完了時間は保証されません。
					</CardDescription>
				</CardHeader>
				<CardContent className="space-y-5">
					<form className="space-y-5" noValidate onSubmit={submit}>
						{context.kind === "initial" ? (
							<div className="space-y-2">
								<Label htmlFor="generation-topic">題材（必須）</Label>
								<Input
									aria-required="true"
									disabled={busy}
									id="generation-topic"
									onChange={(event) => setTopic(event.target.value)}
									ref={topicRef}
									value={topic}
								/>
								{message && !topic.trim() && outcome === "ready" && (
									<p
										className="text-destructive text-sm"
										id="generation-topic-error"
									>
										{message}
									</p>
								)}
							</div>
						) : (
							<p>{context.sourceSummary}</p>
						)}
						<div className="space-y-2">
							<Label htmlFor="generation-instructions">
								指示（{context.kind === "initial" ? "任意" : "必須"}）
							</Label>
							<textarea
								className="border-input min-h-24 w-full rounded-md border bg-transparent px-3 py-2 text-sm"
								disabled={busy}
								id="generation-instructions"
								required={context.kind === "revision"}
								onChange={(event) => setInstructions(event.target.value)}
								ref={instructionsRef}
								value={instructions}
							/>
							{context.kind === "revision" &&
								message &&
								!instructions.trim() &&
								outcome === "ready" && (
									<p
										className="text-destructive text-sm"
										id="generation-instructions-error"
									>
										{message}
									</p>
								)}
						</div>
						<Button disabled={busy} type="submit">
							{busy && (
								<LoaderCircle aria-hidden="true" className="animate-spin" />
							)}
							{busy
								? "生成中"
								: context.kind === "initial"
									? "生成する"
									: "修正して生成する"}
						</Button>
					</form>
					<div aria-atomic="true" aria-live="polite">
						{outcome === "succeeded" && message && (
							<Alert variant="success">
								<CircleCheck aria-hidden="true" />
								<AlertTitle>候補を保存しました</AlertTitle>
								<AlertDescription>{message}</AlertDescription>
							</Alert>
						)}
						{outcome === "failed" && message && (
							<Alert variant="destructive">
								<AlertCircle aria-hidden="true" />
								<AlertTitle>生成を完了できませんでした</AlertTitle>
								<AlertDescription>{message}</AlertDescription>
							</Alert>
						)}
						{busy && (
							<p ref={progressRef} role="status" tabIndex={-1}>
								生成中です。完了時間は保証されません。
							</p>
						)}
					</div>
				</CardContent>
			</Card>
		</main>
	);
}
