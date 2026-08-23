import { createElement, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";

import "./index.css";
import {
	AdminAuthScreen,
	CodexAuthenticationPanel,
} from "@/features/admin-auth/components";
import type { AdminAuthScreenProps } from "@/features/admin-auth/components/AdminAuthScreen";
import { AdminAuthProvider } from "@/features/admin-auth/hooks/useAdminAuth";
import { GenerationScreen } from "@/features/generation/components/GenerationScreen";
import type { GenerationContext } from "@/features/generation/types";

const revisionStateKey = "topic2htmlGenerationRevision";

function generationContext(value: unknown): GenerationContext {
	if (
		typeof value !== "object" ||
		value === null ||
		!(revisionStateKey in value)
	) {
		return { kind: "initial" };
	}

	const revision = value[revisionStateKey];
	if (typeof revision !== "object" || revision === null) {
		return { kind: "initial" };
	}

	const fields = revision as Record<string, unknown>;
	if (
		typeof fields.sourceVersionID !== "string" ||
		fields.sourceVersionID === "" ||
		typeof fields.sourceSummary !== "string" ||
		fields.sourceSummary === ""
	) {
		return { kind: "initial" };
	}

	return {
		kind: "revision",
		sourceVersionID: fields.sourceVersionID,
		sourceSummary: fields.sourceSummary,
	};
}

function GenerationRoute() {
	const [context, setContext] = useState(() =>
		generationContext(window.history.state),
	);
	useEffect(() => {
		const updateContext = () =>
			setContext(generationContext(window.history.state));
		window.addEventListener("popstate", updateContext);
		return () => window.removeEventListener("popstate", updateContext);
	}, []);
	return createElement(GenerationScreen, { context });
}

function usePathname() {
	const [pathname, setPathname] = useState(() => window.location.pathname);
	useEffect(() => {
		const updatePathname = () => setPathname(window.location.pathname);
		window.addEventListener("popstate", updatePathname);
		return () => window.removeEventListener("popstate", updatePathname);
	}, []);
	return pathname;
}

function ManagementApplication() {
	const pathname = usePathname();
	if (pathname === "/admin/generate") return createElement(GenerationRoute);
	if (pathname === "/admin/settings/codex-authentication") {
		return createElement<AdminAuthScreenProps>(AdminAuthScreen, {
			authenticatedContent: createElement(CodexAuthenticationPanel),
		});
	}
	return createElement(AdminAuthScreen);
}

const root = document.getElementById("root");
if (!root) throw new Error("management UI root is missing");

createRoot(root).render(
	createElement(AdminAuthProvider, null, createElement(ManagementApplication)),
);
