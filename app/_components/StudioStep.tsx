"use client";

import { type GenerateResult } from "./types";

type StudioStepProps = {
  isZh: boolean;
  busy: string;
  tab: string;
  latex: string;
  result: GenerateResult | null;
  onTabChange: (tab: string) => void;
  onLatexChange: (latex: string) => void;
  onCompile: () => void;
};

export function StudioStep({
  isZh,
  busy,
  tab,
  latex,
  result,
  onTabChange,
  onLatexChange,
  onCompile,
}: StudioStepProps) {
  return (
    <>
      <div className="score-card">
        <div>
          <span>{isZh ? "证据匹配度" : "GROUNDED MATCH"}</span>
          <strong>{result ? `${result.match_score}%` : "—"}</strong>
        </div>
        <div className="score-bar">
          <i style={{ width: `${result ? result.match_score : 0}%` }} />
        </div>
        <p>
          {result
            ? isZh
              ? `${result.direct_matches} 条直接/部分匹配 | ${result.gaps.length} 条诚实标注的能力缺口`
              : `${result.direct_matches} matched requirements | ${result.gaps.length} honest gaps`
            : isZh
              ? "尚未生成定制简历。请先在第 01 步核对并勾选事实库，再点击右上角“生成定制简历”。"
              : "No application pack generated yet. Confirm your facts in step 01 and click Generate application pack."}
        </p>
      </div>

      <div className="tabs">
        <button className={tab === "resume" ? "active" : ""} onClick={() => onTabChange("resume")}>
          {isZh ? "经历改写" : "Resume patches"}
        </button>
        <button className={tab === "latex" ? "active" : ""} onClick={() => onTabChange("latex")}>
          LaTeX
        </button>
        <button className={tab === "trace" ? "active" : ""} onClick={() => onTabChange("trace")}>
          {isZh ? "Agent 轨迹" : "Agent trace"}
        </button>
      </div>

      {tab === "resume" && (
        <div className="patch-list">
          {result ? (
            result.patches.map((patch, index) => (
              <article className="patch" key={`${patch.fact_ids.join("-")}-${index}`}>
                <div className="patch-top">
                  <strong>{patch.section}</strong>
                  <span>GROUNDED</span>
                </div>
                <p className="removed">- {patch.original}</p>
                <p className="added">+ {patch.rewritten}</p>
                <footer>
                  {patch.fact_ids.join(" | ")}{" "}
                  {patch.requirement_ids.length > 0 && (
                    <>
                      <span>to</span> {patch.requirement_ids.join(" | ")}
                    </>
                  )}
                </footer>
              </article>
            ))
          ) : (
            <article className="patch">
              <div className="patch-top">
                <strong>{isZh ? "等待生成" : "Awaiting generation"}</strong>
                <span>{isZh ? "未生成" : "PENDING"}</span>
              </div>
              <p>
                {isZh
                  ? "生成后这里会展示每条简历改写对应的原始事实与岗位要求映射。"
                  : "Generated resume patches and their cited fact IDs will appear here."}
              </p>
            </article>
          )}
        </div>
      )}

      {tab === "latex" && (
        <>
          <textarea
            className="code-editor"
            rows={23}
            value={latex}
            onChange={(e) => onLatexChange(e.target.value)}
            spellCheck={false}
          />
          <button className="secondary wide" onClick={onCompile} disabled={!!busy}>
            {busy === "compile"
              ? isZh
                ? "编译中..."
                : "Compiling..."
              : isZh
                ? "编译并刷新 PDF"
                : "Compile and refresh PDF"}
          </button>
        </>
      )}

      {tab === "trace" && (
        <div className="trace">
          {result ? (
            result.trace.map((item, index) => (
              <div key={`${item.node}-${index}`}>
                <span>{index + 1}</span>
                <strong>{item.node}</strong>
                <small>{item.detail}</small>
                <b>{item.status}</b>
              </div>
            ))
          ) : (
            <div>
              <span>—</span>
              <strong>{isZh ? "暂无轨迹" : "No trace yet"}</strong>
              <small>
                {isZh
                  ? "运行生成流程后，将显示 Fact Ledger → JD Parser → Evidence Matcher → Critic 的执行记录。"
                  : "Run generation to inspect the Fact Ledger → JD Parser → Matcher → Critic trace."}
              </small>
              <b>{isZh ? "待运行" : "IDLE"}</b>
            </div>
          )}
        </div>
      )}
    </>
  );
}
