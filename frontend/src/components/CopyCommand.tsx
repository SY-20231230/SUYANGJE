import { useState } from "react";
import type { Guide } from "../types/api";
import { PHASE } from "./format";
import { Notice, Panel } from "./ui";

export const LAB_VERIFY_COMMAND = ".\\.venv\\Scripts\\python.exe scripts\\lab.py verify";

/** Puts text on the clipboard and does nothing else: no request, no process, no AI call. */
export async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    return false;
  }
}

export function CopyButton({ text, label }: { text: string; label: string }) {
  const [state, setState] = useState<"idle" | "done" | "failed">("idle");
  const copy = async () => {
    setState((await copyText(text)) ? "done" : "failed");
    window.setTimeout(() => setState("idle"), 2500);
  };
  return <button type="button" className="button small" onClick={copy} aria-live="polite">{state === "done" ? "복사됨" : state === "failed" ? "복사 실패. 직접 선택하세요" : label}</button>;
}

export function Command({ text, label = "명령어 복사" }: { text: string; label?: string }) {
  return <div className="command"><code>{text}</code><CopyButton text={text} label={label} /></div>;
}

/** Shown while a finished run still has agent steps left. The administrator runs the command. */
export function GuidePanel({ guide, runId, started }: { guide: Guide; runId: string; started: boolean }) {
  if (!guide.available || !guide.command) return null;
  return (
    <Panel title="AI 분석 실행 안내" aside={<span className="badge mute">{started ? "AI 분석 미완료" : "AI 분석 미실행"}</span>}>
      <dl className="pairs">
        <dt>Run ID</dt><dd className="inline"><code>{runId}</code><CopyButton text={runId} label="Run ID 복사" /></dd>
        <dt>예상 호출</dt><dd>Claude 최대 {guide.expected_calls}회 <span className="dim">({guide.steps.map((s) => s.replace(/[A-Z_]+$/, (p) => PHASE[p] ?? p)).join(", ")})</span></dd>
        <dt>실행 위치</dt><dd>SUYANGJE 폴더(start.ps1이 있는 폴더)에서 연 PowerShell</dd>
      </dl>
      <Command text={guide.command} />
      <Notice tone="warn">이 명령을 실행하면 마스킹된 검증 결과가 Claude 서비스로 전송되고, 로그인한 Claude 계정의 사용량이 소비됩니다. 내용에 동의할 때만 직접 실행하세요. 복사만으로는 아무것도 실행되지 않습니다.</Notice>
    </Panel>
  );
}
