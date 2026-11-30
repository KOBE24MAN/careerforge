"use client";

/* eslint-disable @next/next/no-img-element -- Uploaded data URLs stay local and do not use an image proxy. */

import { type Candidate, type CompileArtifacts, type GenerateResult, type ResumeDoc } from "./types";

type ResumePreviewProps = {
  apiBase: string;
  isZh: boolean;
  busy: string;
  candidate: Candidate;
  resume: ResumeDoc;
  result: GenerateResult | null;
  artifacts: CompileArtifacts | null;
  onCompile: () => void;
};

export function ResumePreview({
  apiBase,
  isZh,
  busy,
  candidate,
  resume,
  result,
  artifacts,
  onCompile,
}: ResumePreviewProps) {
  const pdfUrl = artifacts?.pdf_url || result?.pdf_url || null;
  const zipUrl = artifacts?.zip_url || result?.zip_url || null;
  const contactLine = [candidate.location, candidate.email, candidate.phone].filter(Boolean).join(" | ");

  return (
    <aside className="preview-panel">
      <div className="preview-head">
        <div>
          <span className="eyebrow">{isZh ? "实时输出" : "LIVE OUTPUT"}</span>
          <h2>{isZh ? "中文简历预览" : "Resume preview"}</h2>
        </div>
        <div className="preview-actions">
          {pdfUrl && (
            <a href={`${apiBase}${pdfUrl}`} target="_blank" rel="noreferrer">
              PDF
            </a>
          )}
          {zipUrl && <a href={`${apiBase}${zipUrl}`}>Overleaf ZIP</a>}
          <button onClick={onCompile} disabled={!!busy}>
            {isZh ? "刷新" : "Refresh"}
          </button>
        </div>
      </div>

      {pdfUrl ? (
        <iframe title="Compiled resume PDF" className="pdf-frame" src={`${apiBase}${pdfUrl}#toolbar=0&navpanes=0`} />
      ) : (
        <div className={`paper ${isZh ? "paper-zh" : "paper-en"}`}>
          <header className={isZh && candidate.avatar_data_url ? "with-photo" : ""}>
            <div>
              <h2>{candidate.name}</h2>
              {contactLine && <p>{contactLine}</p>}
            </div>
            {isZh && candidate.avatar_data_url && <img src={candidate.avatar_data_url} alt="简历头像" />}
          </header>

          <section>
            <h3>{isZh ? "个人优势" : "PROFILE"}</h3>
            <p>{resume.summary}</p>
          </section>

          <section>
            <h3>{isZh ? "教育背景" : "EDUCATION"}</h3>
            {resume.education.map((item, index) => (
              <div className="resume-item" key={`${item.institution}-${index}`}>
                <div>
                  <strong>{item.institution}</strong>
                  <span>{item.dates}</span>
                </div>
                <p>{item.degree}</p>
              </div>
            ))}
          </section>

          <section>
            <h3>{isZh ? "工程与实践经历" : "EXPERIENCE"}</h3>
            {resume.experience.map((item, index) => (
              <div className="resume-item" key={`${item.title}-${index}`}>
                <div>
                  <strong>
                    {item.title}
                    {item.organization ? ` | ${item.organization}` : ""}
                  </strong>
                  <span>{item.dates}</span>
                </div>
                <ul>
                  {item.bullets.map((bullet, bulletIdx) => (
                    <li key={`${bulletIdx}-${bullet}`}>{bullet}</li>
                  ))}
                </ul>
              </div>
            ))}
          </section>

          <section>
            <h3>{isZh ? "项目经历" : "PROJECTS"}</h3>
            {resume.projects.map((item, index) => (
              <div className="resume-item" key={`${item.name}-${index}`}>
                <div>
                  <strong>{item.name}</strong>
                  <span>{item.technologies.join(" | ")}</span>
                </div>
                <ul>
                  {item.bullets.map((bullet, bulletIdx) => (
                    <li key={`${bulletIdx}-${bullet}`}>{bullet}</li>
                  ))}
                </ul>
              </div>
            ))}
          </section>

          <section>
            <h3>{isZh ? "专业技能" : "SKILLS"}</h3>
            <p>{resume.skills.join(" | ")}</p>
          </section>

          <footer>
            {isZh ? "所有项目与经历表述均来自候选人已核验事实。" : "Every claim is linked to a verified candidate fact."}
          </footer>
        </div>
      )}

      <div className="preview-status">
        {result ? (
          <>
            <span>
              {pdfUrl
                ? isZh
                  ? "PDF 已编译"
                  : "PDF COMPILED"
                : isZh
                  ? "Overleaf ZIP 就绪"
                  : "OVERLEAF ZIP READY"}
            </span>
            <span>
              {isZh
                ? `${result.direct_matches} 项匹配 / ${result.gaps.length} 项缺口`
                : `${result.direct_matches} MATCHED / ${result.gaps.length} GAPS`}
            </span>
            <span>
              {result.critic_rejected
                ? isZh
                  ? `已拦截 ${result.critic_rejected} 条无依据改写`
                  : `${result.critic_rejected} UNSUPPORTED FILTERED`
                : isZh
                  ? "0 条无依据陈述"
                  : "0 UNSUPPORTED CLAIMS"}
            </span>
          </>
        ) : (
          <>
            <span>{isZh ? "草稿预览" : "DRAFT PREVIEW"}</span>
            <span>
              {pdfUrl
                ? isZh
                  ? "PDF 已编译"
                  : "PDF COMPILED"
                : zipUrl
                  ? isZh
                    ? "Overleaf ZIP 就绪"
                    : "OVERLEAF ZIP READY"
                  : isZh
                    ? "尚未生成定制包"
                    : "NOT GENERATED YET"}
            </span>
          </>
        )}
      </div>
    </aside>
  );
}
