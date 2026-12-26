import { useParams } from "react-router-dom";
import { api } from "../api/client";
import { useApi } from "../api/useApi";
import { ReportView } from "../components/ReportView";
import { shortId } from "../components/format";
import { ErrorNotice, Loading, RunTabs } from "../components/ui";

export function ReportPage() {
  const runId = useParams().runId!;
  const view = useApi(`report:${runId}`, (s) => api.report(runId, s));
  if (!view.data) return view.error ? <ErrorNotice error={view.error} /> : <Loading />;
  return (
    <>
      <div className="page-head">
        <h1>{view.data.run.display.target} 보고서 <small className="mono">{shortId(runId)}</small></h1>
        {view.data.report_state !== "NOT_AVAILABLE" && <div className="actions"><a className="button" href={api.exportUrl(runId, "markdown")}>Markdown 받기</a><a className="button" href={api.exportUrl(runId, "json")}>JSON 받기</a></div>}
      </div>
      <RunTabs runId={runId} active="report" />
      <ReportView report={view.data} />
    </>
  );
}
