"use client";

import { type Job } from "./types";

type JobStepProps = {
  isZh: boolean;
  busy: string;
  job: Job;
  onJobChange: (job: Job) => void;
  onParseJob: () => void;
};

export function JobStep({ isZh, busy, job, onJobChange, onParseJob }: JobStepProps) {
  return (
    <>
      <div className="field-grid">
        <label>
          {isZh ? "公司" : "Company"}
          <input value={job.company} onChange={(e) => onJobChange({ ...job, company: e.target.value })} />
        </label>
        <label>
          {isZh ? "岗位" : "Role"}
          <input value={job.title} onChange={(e) => onJobChange({ ...job, title: e.target.value })} />
        </label>
      </div>

      <label className="wide-label">
        {isZh ? "公开 JD 网页" : "Public JD URL"}
        <small>
          {isZh
            ? "支持 JobPosting 结构化数据、常见内嵌 JSON 与已适配的动态校招站点；若网站限制抓取，可在下方粘贴 JD。"
            : "Supports JobPosting metadata, common embedded JSON, and adapted campus-career sites; paste the JD below when retrieval is blocked."}
        </small>
        <input
          placeholder="https://company.com/jobs/..."
          value={job.url}
          onChange={(e) => onJobChange({ ...job, url: e.target.value })}
        />
      </label>

      <div className="or">
        <span>{isZh ? "或直接粘贴岗位描述" : "OR PASTE THE DESCRIPTION"}</span>
      </div>

      <label className="wide-label">
        {isZh ? "岗位描述" : "Job description"}
        <textarea
          rows={14}
          value={job.description}
          onChange={(e) => onJobChange({ ...job, description: e.target.value })}
        />
      </label>

      <button className="secondary wide" onClick={onParseJob} disabled={!!busy}>
        {busy === "parse" ? (isZh ? "解析中..." : "Parsing...") : isZh ? "读取并解析 JD" : "Parse and structure JD"}
      </button>
    </>
  );
}
