import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import type { ApiError } from "../api/client";
import type { Run, Summary } from "../types/api";
import { type Tone, duration, percent } from "./format";

export function Badge({ of: [label, tone], code }: { of: [string, Tone]; code?: string }) {
  return <span className={`badge ${tone}`} title={code}>{label}</span>;
}

export function Panel({ title, aside, children }: { title: string; aside?: ReactNode; children: ReactNode }) {
  return (
    <section className="panel">
      <header><h2>{title}</h2>{aside && <div className="aside">{aside}</div>}</header>
      {children}
    </section>
  );
}

export function Notice({ tone = "info", children }: { tone?: Tone; children: ReactNode }) {
  return <div className={`notice ${tone}`} role={tone === "bad" ? "alert" : undefined}>{children}</div>;
}

export function ErrorNotice({ error }: { error: ApiError | null }) {
  if (!error) return null;
  return (
    <Notice tone="bad">
      <strong>{error.message}</strong> <code>{error.code}</code>
      {error.details.length > 0 && <ul>{error.details.map((d) => <li key={d}>{d}</li>)}</ul>}
    </Notice>
  );
}

export const Empty = ({ children }: { children: ReactNode }) => <p className="empty">{children}</p>;
export const Loading = () => <p className="empty" role="status">불러오는 중</p>;

const SEGMENTS: [keyof Summary, string, Tone][] = [
  ["pass", "통과", "good"], ["finding", "정책 위반", "bad"], ["inconclusive", "미판정", "warn"], ["error", "오류", "warn"], ["skipped", "미실행", "mute"],
];

/** Counts by verdict, as a proportional bar plus a labelled legend. */
export function VerdictBar({ summary }: { summary: Summary }) {
  const recorded = SEGMENTS.reduce((n, [k]) => n + (summary[k] ?? 0), 0);
  return (
    <div className="verdict-bar">
      <div className="track" aria-hidden="true">
        {SEGMENTS.map(([key, , tone]) => (summary[key] ? <span key={key} className={`fill ${tone} ${key}`} style={{ flexGrow: summary[key] as number }} /> : null))}
        {summary.planned > recorded && <span className="fill pending" style={{ flexGrow: summary.planned - recorded }} />}
      </div>
      <dl>
        {SEGMENTS.map(([key, label, tone]) => (
          <div key={key}><dt><i className={`${tone} ${key}`} />{label}</dt><dd>{summary[key]}</dd></div>
        ))}
      </dl>
    </div>
  );
}

export function RunFigures({ run }: { run: Run }) {
  return (
    <dl className="figures">
      <div><dt>계획 항목</dt><dd>{run.summary.planned}</dd></div>
      <div><dt>판정 완료율</dt><dd>{percent(run.summary.completion_rate)}</dd></div>
      <div><dt>판정 통과율</dt><dd>{percent(run.summary.pass_rate)}</dd></div>
      <div><dt>실행 시간</dt><dd>{duration(run.duration_ms)}</dd></div>
      <div><dt>전송 요청</dt><dd>{run.request_count}<small> / {run.max_requests}</small></dd></div>
    </dl>
  );
}

export function RunTabs({ runId, active }: { runId: string; active: "detail" | "agents" | "report" }) {
  const tabs = [["detail", "", "검증 결과"], ["agents", "/agents", "에이전트 관제"], ["report", "/report", "종합 보고서"]] as const;
  return (
    <nav className="tabs" aria-label="실행 화면">
      {tabs.map(([key, path, label]) => (
        <Link key={key} to={`/runs/${runId}${path}`} aria-current={active === key ? "page" : undefined}>{label}</Link>
      ))}
    </nav>
  );
}
