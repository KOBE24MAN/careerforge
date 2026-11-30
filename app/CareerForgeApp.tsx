"use client";

import { useEffect, useMemo, useState } from "react";

import { InterviewStep } from "./_components/InterviewStep";
import { JobStep } from "./_components/JobStep";
import { ProfileStep } from "./_components/ProfileStep";
import { ResumePreview } from "./_components/ResumePreview";
import { StudioStep } from "./_components/StudioStep";
import {
  type Candidate,
  type CompileArtifacts,
  defaultCandidate,
  defaultJob,
  demoLatex,
  demoLatexZh,
  demoResume,
  demoResumeZh,
  type GenerateResult,
  type Job,
  type ParsedJD,
  parseFacts,
  type Provider,
  type ResumeLanguage,
} from "./_components/types";

// Local development uses a same-origin Vite proxy. This avoids browser CORS and
// private-network restrictions while keeping the FastAPI service on loopback.
const API = process.env.NEXT_PUBLIC_API_BASE || "/careerforge-api";

export function CareerForgeApp() {
  const [step, setStep] = useState("profile");
  const [tab, setTab] = useState("resume");
  const [busy, setBusy] = useState("");
  const [notice, setNotice] = useState("已载入虚构示例资料，使用前请替换为本人已核验的经历");
  const [resumeLanguage, setResumeLanguage] = useState<ResumeLanguage>("zh");
  const [provider, setProvider] = useState<Provider>({
    provider: "offline",
    model: "offline",
    base_url: "",
    api_key: "",
  });
  const [candidate, setCandidate] = useState<Candidate>(defaultCandidate);
  const [job, setJob] = useState<Job>(defaultJob);
  const [parsedJd, setParsedJd] = useState<ParsedJD | null>(null);
  const [factsConfirmed, setFactsConfirmed] = useState(false);
  const [draftReady, setDraftReady] = useState(false);
  const [result, setResult] = useState<GenerateResult | null>(null);
  const [compiledArtifacts, setCompiledArtifacts] = useState<CompileArtifacts | null>(null);
  const [latex, setLatex] = useState(demoLatexZh);

  const isZh = resumeLanguage === "zh";
  const resume =
    result?.resume ||
    (isZh
      ? {
          ...demoResumeZh,
          education: [
            { institution: candidate.school, degree: candidate.degree, dates: candidate.graduation },
            {
              institution: candidate.undergraduate_school,
              degree: candidate.undergraduate_degree,
              dates: candidate.undergraduate_graduation,
            },
          ].filter((item) => item.institution),
        }
      : demoResume);
  const factCount = useMemo(() => parseFacts(candidate.facts).length, [candidate.facts]);

  useEffect(() => {
    try {
      const saved = window.localStorage.getItem("careerforge-profile-v2");
      if (saved) setCandidate({ ...defaultCandidate, ...JSON.parse(saved), avatar_data_url: "" });
    } catch {
      setNotice("个人信息草稿读取失败，已恢复默认模板");
    } finally {
      setDraftReady(true);
    }
  }, []);

  useEffect(() => {
    if (!draftReady) return;
    const profile = { ...candidate, avatar_data_url: "" };
    try {
      window.localStorage.setItem("careerforge-profile-v2", JSON.stringify(profile));
    } catch {
      setNotice("个人信息已更新，但浏览器本地保存失败");
    }
  }, [candidate, draftReady]);

  async function request<T>(path: string, body: unknown): Promise<T> {
    let response: Response;
    try {
      response = await fetch(`${API}${path}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
    } catch {
      throw new Error(
        isZh
          ? `无法连接本地后端 ${API}。请确认后端服务已启动，然后刷新页面。`
          : `Could not reach backend ${API}. Verify the FastAPI server is running and reload.`,
      );
    }
    const raw = await response.text();
    let payload: { detail?: string; message?: string } & Record<string, unknown>;
    try {
      payload = raw ? JSON.parse(raw) : {};
    } catch {
      throw new Error(
        isZh
          ? `后端返回了无法解析的响应 (${response.status})`
          : `Backend returned an unreadable response (${response.status})`,
      );
    }
    if (!response.ok) {
      throw new Error(payload.detail || payload.message || `Request failed: ${response.status}`);
    }
    return payload as T;
  }

  function switchLanguage(language: ResumeLanguage) {
    setResumeLanguage(language);
    setResult(null);
    setCompiledArtifacts(null);
    setLatex(language === "zh" ? demoLatexZh : demoLatex);
    setNotice(language === "zh" ? "已切换为中文简历，请重新生成" : "Switched to English resume; regenerate the pack");
  }

  function handleJobChange(nextJob: Job) {
    if (nextJob.description !== job.description || nextJob.url !== job.url) {
      setParsedJd(null);
    }
    setJob(nextJob);
  }

  function handleAvatarUpload(file?: File) {
    if (!file) return;
    if (!/^image\/(png|jpeg|webp)$/.test(file.type)) {
      setNotice(isZh ? "头像仅支持 JPG、PNG 或 WebP" : "Use a JPG, PNG, or WebP image");
      return;
    }
    if (file.size > 4 * 1024 * 1024) {
      setNotice(isZh ? "头像文件不能超过 4 MB" : "Avatar must be smaller than 4 MB");
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      const dataUrl = typeof reader.result === "string" ? reader.result : "";
      const image = new Image();
      image.onload = () => {
        if (image.width < 120 || image.height < 120) {
          setNotice(isZh ? "头像分辨率至少为 120 × 120" : "Avatar must be at least 120 × 120 pixels");
          return;
        }
        setCandidate((value) => ({ ...value, avatar_data_url: dataUrl }));
        setNotice(isZh ? "头像已添加，将写入中文简历和 Overleaf ZIP" : "Avatar added for the Chinese resume");
      };
      image.onerror = () => setNotice(isZh ? "无法读取该头像文件" : "The avatar could not be read");
      image.src = dataUrl;
    };
    reader.readAsDataURL(file);
  }

  async function testProvider() {
    setBusy("provider");
    setNotice(isZh ? "正在测试大模型服务连接..." : "Testing encrypted-in-transit provider connection...");
    try {
      const data = await request<{ ok: boolean; model: string; latency_ms: number }>("/api/provider/test", provider);
      setNotice(
        isZh
          ? `已连接 ${data.model}（耗时 ${data.latency_ms} ms）`
          : `Connected to ${data.model} in ${data.latency_ms} ms`,
      );
    } catch (error) {
      setNotice(error instanceof Error ? error.message : isZh ? "模型连接测试失败" : "Provider test failed");
    } finally {
      setBusy("");
    }
  }

  async function parseJob() {
    setBusy("parse");
    setNotice(isZh ? "正在读取网页并提取岗位要求..." : "Extracting responsibilities and requirements...");
    try {
      const data = await request<ParsedJD>("/api/jd/parse", {
        provider,
        url: job.url || null,
        text: job.url.trim() ? null : job.description || null,
      });
      setJob((value) => ({
        ...value,
        company: data.company || value.company,
        title: data.title || value.title,
        description: data.description,
      }));
      setParsedJd(data);
      const count = data.requirements?.length || 0;
      setNotice(
        data.warning ||
          (isZh
            ? `岗位读取成功：${data.company || job.company}，提取 ${count} 条要求`
            : `JD parsed: ${count} requirements extracted`),
      );
    } catch (error) {
      setNotice(error instanceof Error ? error.message : isZh ? "JD 解析失败" : "JD parsing failed");
    } finally {
      setBusy("");
    }
  }

  async function generate() {
    setBusy("generate");
    setNotice(isZh ? "正在匹配岗位要求与已核验经历..." : "Matching requirements to verified facts...");
    try {
      const reusableJd = parsedJd && parsedJd.description === job.description ? parsedJd : null;
      const data = await request<GenerateResult>("/api/generate", {
        provider,
        candidate: { ...candidate, facts: parseFacts(candidate.facts) },
        job,
        resume_language: resumeLanguage,
        parsed_jd: reusableJd,
      });
      setResult(data);
      setCompiledArtifacts(null);
      setLatex(data.latex_source);
      setTab("resume");
      setStep("studio");
      setNotice(
        data.compile_warning
          ? isZh
            ? `简历已生成 | 匹配度 ${data.match_score}% | 本机未安装 TeX，可下载 Overleaf ZIP`
            : `Pack ready | ${data.match_score}% match | ${data.compile_warning}`
          : isZh
            ? `简历已生成 | 证据匹配度 ${data.match_score}%`
            : `Application pack ready | ${data.match_score}% grounded match`,
      );
    } catch (error) {
      setNotice(error instanceof Error ? error.message : isZh ? "生成失败" : "Generation failed");
    } finally {
      setBusy("");
    }
  }

  async function compile() {
    setBusy("compile");
    setNotice(isZh ? "正在编译 LaTeX..." : "Compiling LaTeX in an isolated workspace...");
    try {
      const data = await request<CompileArtifacts>("/api/compile", {
        latex_source: latex,
        candidate_name: candidate.name,
        avatar_data_url: isZh ? candidate.avatar_data_url : "",
      });
      setCompiledArtifacts(data);
      setResult((value) => (value ? { ...value, ...data } : value));
      setNotice(
        data.compile_warning ||
          (isZh ? "PDF 与 Overleaf 压缩包已编译完成" : "PDF and Overleaf package compiled"),
      );
    } catch (error) {
      setNotice(error instanceof Error ? error.message : isZh ? "编译失败" : "Compilation failed");
    } finally {
      setBusy("");
    }
  }

  const navItems: [string, string, string][] = [
    ["profile", "01", isZh ? "个人信息与事实" : "Profile & facts"],
    ["job", "02", isZh ? "目标岗位" : "Target role"],
    ["studio", "03", isZh ? "简历优化" : "Tailoring studio"],
    ["interview", "04", isZh ? "面试题库" : "Interview kit"],
  ];

  const panelHeading =
    step === "job"
      ? isZh
        ? "目标岗位"
        : "Target opportunity"
      : step === "studio"
        ? isZh
          ? "简历优化结果"
          : "Tailoring controls"
        : step === "interview"
          ? isZh
            ? "面试准备"
            : "Interview focus"
          : isZh
            ? "个人信息"
            : "Candidate profile";

  return (
    <main className="app-shell">
      <aside className="rail">
        <div className="brand">
          <span className="brand-mark">CF</span>
          <div>
            <strong>CareerForge</strong>
            <small>{isZh ? "证据约束求职 Agent" : "Evidence-grounded career agent"}</small>
          </div>
        </div>
        <nav aria-label="Workflow">
          {navItems.map(([id, number, label]) => (
            <button key={id} className={step === id ? "nav-item active" : "nav-item"} onClick={() => setStep(id)}>
              <span>{number}</span>
              {label}
            </button>
          ))}
        </nav>
        <div className="rail-card">
          <span className="pulse" />
          {notice}
        </div>
        <div className="rail-footer">
          <span>{isZh ? "本地优先" : "LOCAL FIRST"}</span>
          <p>
            {isZh
              ? "事实与生成文件保留在本机，API Key 不会持久化。"
              : "Facts and artifacts stay on your machine. Keys are never persisted."}
          </p>
        </div>
      </aside>

      <section className="workspace">
        <header className="topbar">
          <div>
            <span className="eyebrow">{isZh ? "求职申请工作台" : "APPLICATION WORKSPACE"}</span>
            <h1>{job.title || (isZh ? "未命名岗位" : "Untitled role")}</h1>
            <p>
              {job.company || (isZh ? "请选择目标公司" : "Choose a target company")} | {candidate.name}
            </p>
          </div>
          <div className="top-actions">
            <div className="language-toggle" role="group" aria-label="Resume language">
              <button className={isZh ? "active" : ""} onClick={() => switchLanguage("zh")}>
                中文简历
              </button>
              <button className={!isZh ? "active" : ""} onClick={() => switchLanguage("en")}>
                English CV
              </button>
            </div>
            <span className="fact-badge">
              {factCount} {isZh ? "条经历事实" : "experience facts"}
            </span>
            <button
              className="primary"
              onClick={generate}
              disabled={!!busy || !factsConfirmed}
              title={!factsConfirmed ? (isZh ? "请先确认经历事实" : "Confirm the experience facts first") : undefined}
            >
              {busy === "generate"
                ? isZh
                  ? "生成中..."
                  : "Forging..."
                : isZh
                  ? "生成定制简历"
                  : "Generate application pack"}
            </button>
          </div>
        </header>

        <div className="content-grid">
          <section className="control-panel">
            <div className="panel-heading">
              <div>
                <span className="eyebrow">{isZh ? "输入与优化" : "INPUT"}</span>
                <h2>{panelHeading}</h2>
              </div>
              <span className="status-chip">
                {result ? (isZh ? "已生成" : "Generated") : isZh ? "草稿" : "Draft"}
              </span>
            </div>

            {step === "profile" && (
              <ProfileStep
                isZh={isZh}
                busy={busy}
                provider={provider}
                candidate={candidate}
                factsConfirmed={factsConfirmed}
                onProviderChange={setProvider}
                onTestProvider={testProvider}
                onCandidateChange={setCandidate}
                onAvatarUpload={handleAvatarUpload}
                onFactsChange={(facts) => {
                  setCandidate({ ...candidate, facts });
                  setFactsConfirmed(false);
                }}
                onFactsConfirmedChange={setFactsConfirmed}
              />
            )}

            {step === "job" && (
              <JobStep isZh={isZh} busy={busy} job={job} onJobChange={handleJobChange} onParseJob={parseJob} />
            )}

            {step === "studio" && (
              <StudioStep
                isZh={isZh}
                busy={busy}
                tab={tab}
                latex={latex}
                result={result}
                onTabChange={setTab}
                onLatexChange={setLatex}
                onCompile={compile}
              />
            )}

            {step === "interview" && <InterviewStep isZh={isZh} result={result} />}
          </section>

          <ResumePreview
            apiBase={API}
            isZh={isZh}
            busy={busy}
            candidate={candidate}
            resume={resume}
            result={result}
            artifacts={compiledArtifacts}
            onCompile={compile}
          />
        </div>
      </section>
    </main>
  );
}
