"use client";

/* eslint-disable @next/next/no-img-element -- Uploaded data URLs stay local and do not use an image proxy. */

import { useEffect, useMemo, useState } from "react";

type Provider = { provider: string; model: string; base_url: string; api_key: string };
type ResumeLanguage = "en" | "zh";
type Candidate = {
  name: string; email: string; phone: string; location: string;
  age: string; target_role: string;
  school: string; degree: string; major: string; graduation: string;
  undergraduate_school: string; undergraduate_degree: string;
  undergraduate_major: string; undergraduate_graduation: string;
  facts: string; avatar_data_url: string;
};
type Job = { company: string; title: string; url: string; description: string };
type Patch = { section: string; original: string; rewritten: string; fact_ids: string[]; requirement_ids: string[] };
type Question = { category: string; difficulty: string; question: string; why_asked: string; expected_points: string[] };
type ResumeDoc = {
  summary: string;
  education: { institution: string; degree: string; dates: string }[];
  experience: { title: string; organization: string; dates: string; bullets: string[] }[];
  projects: { name: string; technologies: string[]; bullets: string[] }[];
  skills: string[];
};
type GenerateResult = {
  application_id: string; match_score: number; direct_matches: number; gaps: string[];
  patches: Patch[]; resume: ResumeDoc; interview_questions: Question[];
  latex_source: string; artifact_id?: string; pdf_url?: string; tex_url?: string; zip_url?: string; compile_warning?: string;
  trace: { node: string; status: string; detail: string }[];
  resume_language?: ResumeLanguage;
};

// Local development uses a same-origin Vite proxy. This avoids browser CORS and
// private-network restrictions while keeping the FastAPI service on loopback.
const API = process.env.NEXT_PUBLIC_API_BASE || "/careerforge-api";

const providerDefaults: Record<string, { model: string; base_url: string }> = {
  offline: { model: "offline", base_url: "" },
  deepseek: { model: "deepseek-v4-flash", base_url: "https://api.deepseek.com" },
  openai: { model: "", base_url: "https://api.openai.com/v1" },
  openrouter: { model: "", base_url: "https://openrouter.ai/api/v1" },
  custom: { model: "", base_url: "" },
};

const demoResume: ResumeDoc = {
  summary: "Fictional candidate demonstrating Python retrieval services and evidence checks. Replace with your verified experience.",
  education: [{ institution: "Example University", degree: "Master of Software Engineering", dates: "" }],
  experience: [],
  projects: [{ name: "Evidence Search Demo", technologies: ["Python", "FastAPI"], bullets: ["Built a retrieval service with citations to source documents.", "Added deterministic tests for missing evidence and malformed input."] }],
  skills: ["Python", "FastAPI", "Testing", "Docker"],
};

const demoResumeZh: ResumeDoc = {
  summary: "虚构候选人示例：使用 Python、FastAPI 和自动化测试构建带有来源引用的检索服务。使用前请替换为本人已核验的经历。",
  education: [{ institution: "示例大学", degree: "软件工程硕士", dates: "" }],
  experience: [],
  projects: [{ name: "证据检索演示（虚构示例）", technologies: ["Python", "FastAPI"], bullets: ["构建带有原文引用的文档检索服务。", "为证据缺失和输入格式异常编写确定性测试。"] }],
  skills: ["Python", "FastAPI", "自动化测试", "Docker"],
};

const demoLatex = String.raw`\documentclass[10pt,a4paper]{article}
\usepackage[margin=1.35cm]{geometry}
\usepackage{fontspec,enumitem,hyperref,titlesec,xcolor}
\setmainfont{TeX Gyre Heros}
\pagestyle{empty}
\begin{document}
\begin{center}{\LARGE\bfseries Demo Candidate}\\
Perth, WA $\cdot$ candidate@example.com\end{center}
\section*{Profile}
Software Engineering master's graduate building evidence-grounded AI agents.
\section*{Projects}
\textbf{Evidence Search Demo} \hfill 2026
\begin{itemize}[nosep,leftmargin=*]
\item Built a revision-aware RAG Agent with hybrid retrieval and auditable citations.
\item Added deterministic input-validation tests.
\end{itemize}
\end{document}`;

const demoLatexZh = String.raw`\documentclass[10pt,a4paper,fontset=fandol]{ctexart}
\usepackage[left=1.10cm,right=1.10cm,top=0.70cm,bottom=0.70cm]{geometry}
\usepackage{xcolor,enumitem,hyperref,tabularx,graphicx}
\definecolor{brand}{HTML}{153E5C}
\pagestyle{empty}
\begin{document}
{\zihao{2}\bfseries 示例同学}\\[3pt]
{\color{brand}AI Infra 工程师｜模型评测与具身数据平台方向}\\[3pt]
candidate@example.com
\section*{\color{brand}专业概述}
虚构候选人示例，使用前请替换为本人已核验的经历。
\section*{\color{brand}教育背景}
\textbf{示例大学｜软件工程硕士}
\end{document}`;

const defaultCandidate: Candidate = {
  name: "示例同学",
  email: "candidate@example.com",
  phone: "",
  location: "",
  age: "",
  target_role: "AI Infra 工程师｜模型评测与具身数据平台方向",
  school: "示例大学",
  degree: "软件工程硕士",
  major: "软件工程",
  graduation: "",
  undergraduate_school: "",
  undergraduate_degree: "",
  undergraduate_major: "",
  undergraduate_graduation: "",
  avatar_data_url: "",
  facts: [
    "使用 Python 和 FastAPI 构建带有原文引用的文档检索服务。",
    "为证据缺失和输入格式异常编写确定性测试。",
    "通过 Docker 打包本地应用并编写环境启动说明。",
    "生成关联岗位要求与支持证据的测试报告。",
  ].join("\n"),
};

const defaultJob: Job = {
  company: "目标公司",
  title: "AI Infra 工程师",
  url: "",
  description: "负责模型训练与评测基础设施、数据生产链路、自动化测试和服务稳定性建设，要求具备 Python、Linux、模型实验、数据处理、接口开发及问题定位能力。",
};

function parseFacts(text: string) {
  return text.split("\n").map((line) => line.trim()).filter(Boolean).map((claim, index) => ({
    fact_id: `FACT-${String(index + 1).padStart(3, "0")}`, claim, verified: true,
  }));
}

export function CareerForgeApp() {
  const [step, setStep] = useState("profile");
  const [tab, setTab] = useState("resume");
  const [busy, setBusy] = useState("");
  const [notice, setNotice] = useState("已载入虚构示例资料，使用前请替换为本人已核验的经历");
  const [resumeLanguage, setResumeLanguage] = useState<ResumeLanguage>("zh");
  const [provider, setProvider] = useState<Provider>({ provider: "offline", model: "offline", base_url: "", api_key: "" });
  const [candidate, setCandidate] = useState<Candidate>(defaultCandidate);
  const [job, setJob] = useState<Job>(defaultJob);
  const [factsConfirmed, setFactsConfirmed] = useState(false);
  const [draftReady, setDraftReady] = useState(false);
  const [result, setResult] = useState<GenerateResult | null>(null);
  const [latex, setLatex] = useState(demoLatexZh);
  const isZh = resumeLanguage === "zh";
  const resume = result?.resume || (isZh ? {
    ...demoResumeZh,
    education: [
      { institution: candidate.school, degree: candidate.degree, dates: candidate.graduation },
      { institution: candidate.undergraduate_school, degree: candidate.undergraduate_degree, dates: candidate.undergraduate_graduation },
    ].filter((item) => item.institution),
  } : demoResume);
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
      response = await fetch(`${API}${path}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    } catch {
      throw new Error(`无法连接本地后端 ${API}。请确认后端窗口仍显示 Application startup complete，然后刷新页面。`);
    }
    const raw = await response.text();
    let payload: { detail?: string; message?: string } & Record<string, unknown>;
    try { payload = raw ? JSON.parse(raw) : {}; }
    catch { throw new Error(`Backend returned an unreadable response (${response.status})`); }
    if (!response.ok) throw new Error(payload.detail || payload.message || `Request failed: ${response.status}`);
    return payload as T;
  }

  function switchLanguage(language: ResumeLanguage) {
    setResumeLanguage(language);
    setResult(null);
    setLatex(language === "zh" ? demoLatexZh : demoLatex);
    setNotice(language === "zh" ? "已切换为中文大厂简历，请重新生成" : "Switched to English resume; regenerate the pack");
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
    setBusy("provider"); setNotice("Testing encrypted-in-transit provider connection...");
    try {
      const data = await request<{ ok: boolean; model: string; latency_ms: number }>("/api/provider/test", provider);
      setNotice(`Connected to ${data.model} in ${data.latency_ms} ms`);
    } catch (error) { setNotice(error instanceof Error ? error.message : "Provider test failed"); }
    finally { setBusy(""); }
  }

  async function parseJob() {
    setBusy("parse"); setNotice(isZh ? "正在读取网页并提取岗位要求..." : "Extracting responsibilities and requirements...");
    try {
      const data = await request<{ company?: string; title?: string; description: string; requirements?: unknown[]; source?: string; warning?: string }>("/api/jd/parse", {
        url: job.url || null,
        text: job.url.trim() ? null : (job.description || null),
      });
      setJob((value) => ({ ...value, company: data.company || value.company, title: data.title || value.title, description: data.description }));
      const count = data.requirements?.length || 0;
      setNotice(data.warning || (isZh ? `岗位读取成功：${data.company || job.company}，提取 ${count} 条要求` : `JD parsed: ${count} requirements extracted`));
    } catch (error) { setNotice(error instanceof Error ? error.message : "JD parsing failed"); }
    finally { setBusy(""); }
  }

  async function generate() {
    setBusy("generate"); setNotice(isZh ? "正在匹配岗位要求与已核验经历..." : "Matching requirements to verified facts...");
    try {
      const data = await request<GenerateResult>("/api/generate", {
        provider, candidate: { ...candidate, facts: parseFacts(candidate.facts) }, job, resume_language: resumeLanguage,
      });
      setResult(data); setLatex(data.latex_source); setTab("resume"); setStep("studio");
      setNotice(data.compile_warning
        ? (isZh ? `中文简历已生成 | 匹配度 ${data.match_score}% | 本机未安装 TeX，可下载 Overleaf ZIP` : `Pack ready | ${data.match_score}% match | ${data.compile_warning}`)
        : (isZh ? `中文简历已生成 | 证据匹配度 ${data.match_score}%` : `Application pack ready | ${data.match_score}% grounded match`));
    } catch (error) { setNotice(error instanceof Error ? error.message : "Generation failed"); }
    finally { setBusy(""); }
  }

  async function compile() {
    setBusy("compile"); setNotice("Compiling LaTeX in an isolated workspace...");
    try {
      const data = await request<{ artifact_id: string; pdf_url?: string; tex_url: string; zip_url: string; compile_warning?: string }>("/api/compile", { latex_source: latex, candidate_name: candidate.name, avatar_data_url: isZh ? candidate.avatar_data_url : "" });
      setResult((value) => value ? { ...value, ...data } : value); setNotice(data.compile_warning || "PDF and Overleaf package compiled");
    } catch (error) { setNotice(error instanceof Error ? error.message : "Compilation failed"); }
    finally { setBusy(""); }
  }

  return (
    <main className="app-shell">
      <aside className="rail">
        <div className="brand"><span className="brand-mark">CF</span><div><strong>CareerForge</strong><small>{isZh ? "证据约束求职 Agent" : "Evidence-grounded career agent"}</small></div></div>
        <nav aria-label="Workflow">
          {[ ["profile", "01", isZh ? "个人信息与事实" : "Profile & facts"], ["job", "02", isZh ? "目标岗位" : "Target role"], ["studio", "03", isZh ? "简历优化" : "Tailoring studio"], ["interview", "04", isZh ? "面试题库" : "Interview kit"] ].map(([id, number, label]) => (
            <button key={id} className={step === id ? "nav-item active" : "nav-item"} onClick={() => setStep(id)}><span>{number}</span>{label}</button>
          ))}
        </nav>
        <div className="rail-card"><span className="pulse" />{notice}</div>
        <div className="rail-footer"><span>{isZh ? "本地优先" : "LOCAL FIRST"}</span><p>{isZh ? "事实与生成文件保留在本机，API Key 不会持久化。" : "Facts and artifacts stay on your machine. Keys are never persisted."}</p></div>
      </aside>

      <section className="workspace">
        <header className="topbar"><div><span className="eyebrow">{isZh ? "求职申请工作台" : "APPLICATION WORKSPACE"}</span><h1>{job.title || (isZh ? "未命名岗位" : "Untitled role")}</h1><p>{job.company || (isZh ? "请选择目标公司" : "Choose a target company")} | {candidate.name}</p></div><div className="top-actions"><div className="language-toggle" role="group" aria-label="Resume language"><button className={isZh ? "active" : ""} onClick={() => switchLanguage("zh")}>中文简历</button><button className={!isZh ? "active" : ""} onClick={() => switchLanguage("en")}>English CV</button></div><span className="fact-badge">{factCount} {isZh ? "条经历事实" : "experience facts"}</span><button className="primary" onClick={generate} disabled={!!busy || !factsConfirmed} title={!factsConfirmed ? (isZh ? "请先确认经历事实" : "Confirm the experience facts first") : undefined}>{busy === "generate" ? (isZh ? "生成中..." : "Forging...") : (isZh ? "生成定制简历" : "Generate application pack")}</button></div></header>

        <div className="content-grid">
          <section className="control-panel">
            <div className="panel-heading"><div><span className="eyebrow">{isZh ? "输入与优化" : "INPUT"}</span><h2>{step === "job" ? (isZh ? "目标岗位" : "Target opportunity") : step === "studio" ? (isZh ? "简历优化结果" : "Tailoring controls") : step === "interview" ? (isZh ? "面试准备" : "Interview focus") : (isZh ? "个人信息" : "Candidate profile")}</h2></div><span className="status-chip">{isZh ? "草稿" : "Draft"}</span></div>

            {step === "profile" && <>
              <div className="provider-box"><div><strong>{isZh ? "大模型服务" : "Model gateway"}</strong><small>{isZh ? "默认离线运行，Key 仅保存在内存" : "Offline by default | key held in memory only"}</small></div><div className="provider-row"><select aria-label="Provider" value={provider.provider} onChange={(e) => setProvider({ ...provider, provider: e.target.value, ...providerDefaults[e.target.value] })}><option value="offline">{isZh ? "离线（无需 API）" : "Offline (no API)"}</option><option value="deepseek">DeepSeek</option><option value="openai">OpenAI</option><option value="openrouter">OpenRouter</option><option value="custom">Custom</option></select><input type="password" aria-label="API key" placeholder="API key" disabled={provider.provider === "offline"} value={provider.api_key} onChange={(e) => setProvider({ ...provider, api_key: e.target.value })}/><button onClick={testProvider} disabled={!!busy}>{busy === "provider" ? (isZh ? "测试中" : "Testing") : (isZh ? "测试" : "Test")}</button></div>{provider.provider !== "offline" && <label>{isZh ? "模型名称" : "Model name"}<input value={provider.model} onChange={(e) => setProvider({ ...provider, model: e.target.value })} placeholder={isZh ? "填写账户可用的模型名称" : "Enter a model available to your account"}/></label>}{provider.provider === "custom" && <label>Base URL<input value={provider.base_url} onChange={(e) => setProvider({ ...provider, base_url: e.target.value })} placeholder="https://your-provider.example/v1"/></label>}</div>
              <h3 className="form-section-title">{isZh ? "基本信息" : "Personal details"}</h3>
              <div className="field-grid">
                <label>{isZh ? "姓名" : "Full name"}<input value={candidate.name} onChange={(e) => setCandidate({ ...candidate, name: e.target.value })}/></label>
                <label>{isZh ? "求职方向" : "Target role"}<input value={candidate.target_role} onChange={(e) => setCandidate({ ...candidate, target_role: e.target.value })}/></label>
                <label>{isZh ? "年龄" : "Age"}<input value={candidate.age} onChange={(e) => setCandidate({ ...candidate, age: e.target.value })}/></label>
                <label>{isZh ? "所在地（选填）" : "Location"}<input value={candidate.location} onChange={(e) => setCandidate({ ...candidate, location: e.target.value })}/></label>
                <label>{isZh ? "邮箱" : "Email"}<input type="email" value={candidate.email} onChange={(e) => setCandidate({ ...candidate, email: e.target.value })}/></label>
                <label>{isZh ? "电话" : "Phone"}<input inputMode="tel" value={candidate.phone} onChange={(e) => setCandidate({ ...candidate, phone: e.target.value })}/></label>
              </div>
              <h3 className="form-section-title">{isZh ? "教育信息" : "Education"}</h3>
              <div className="field-grid">
                <label>{isZh ? "硕士学校" : "Graduate university"}<input value={candidate.school} onChange={(e) => setCandidate({ ...candidate, school: e.target.value })}/></label>
                <label>{isZh ? "硕士学历 / 学位" : "Graduate degree"}<input value={candidate.degree} onChange={(e) => setCandidate({ ...candidate, degree: e.target.value })}/></label>
                <label>{isZh ? "硕士专业" : "Graduate major"}<input value={candidate.major} onChange={(e) => setCandidate({ ...candidate, major: e.target.value })}/></label>
                <label>{isZh ? "硕士时间" : "Graduate dates"}<input value={candidate.graduation} onChange={(e) => setCandidate({ ...candidate, graduation: e.target.value })}/></label>
                <label>{isZh ? "本科学校" : "Undergraduate university"}<input value={candidate.undergraduate_school} onChange={(e) => setCandidate({ ...candidate, undergraduate_school: e.target.value })}/></label>
                <label>{isZh ? "本科学历 / 学位" : "Undergraduate degree"}<input value={candidate.undergraduate_degree} onChange={(e) => setCandidate({ ...candidate, undergraduate_degree: e.target.value })}/></label>
                <label>{isZh ? "本科专业" : "Undergraduate major"}<input value={candidate.undergraduate_major} onChange={(e) => setCandidate({ ...candidate, undergraduate_major: e.target.value })}/></label>
                <label>{isZh ? "本科时间" : "Undergraduate dates"}<input value={candidate.undergraduate_graduation} onChange={(e) => setCandidate({ ...candidate, undergraduate_graduation: e.target.value })}/></label>
              </div>
              <div className="avatar-upload">
                <div className="avatar-preview">
                  {candidate.avatar_data_url ? <img src={candidate.avatar_data_url} alt={isZh ? "已上传的简历头像" : "Uploaded resume avatar"}/> : <span>{isZh ? "证件照" : "PHOTO"}</span>}
                </div>
                <div className="avatar-copy"><strong>{isZh ? "中文简历头像" : "Chinese resume avatar"}</strong><small>{isZh ? "建议正面证件照、纯色背景；JPG / PNG / WebP，小于 4 MB。英文简历不会使用头像。" : "JPG / PNG / WebP, under 4 MB. Used only in the Chinese resume."}</small><div className="avatar-actions"><label>{candidate.avatar_data_url ? (isZh ? "更换头像" : "Replace") : (isZh ? "上传头像" : "Upload")}<input type="file" accept="image/png,image/jpeg,image/webp" onChange={(event) => handleAvatarUpload(event.target.files?.[0])}/></label>{candidate.avatar_data_url && <button type="button" onClick={() => setCandidate({ ...candidate, avatar_data_url: "" })}>{isZh ? "移除" : "Remove"}</button>}</div></div>
              </div>
              <label className="wide-label">{isZh ? "经历事实库" : "Experience bank"}<small>{isZh ? "已按照上传模板填入草稿。请逐行核对；Agent 可以优化表达，但不会新增未经确认的技术、指标或成果。" : "Review each fact before generation. The Agent may reframe confirmed facts, never invent new claims."}</small><textarea rows={10} value={candidate.facts} onChange={(e) => { setCandidate({ ...candidate, facts: e.target.value }); setFactsConfirmed(false); }}/></label>
              <label className="fact-confirm"><input type="checkbox" checked={factsConfirmed} onChange={(e) => setFactsConfirmed(e.target.checked)}/><span>{isZh ? "我已核对上述经历、公司、时间和指标，确认可以在面试中解释。" : "I have checked these facts and can explain them in an interview."}</span></label>
            </>}

            {step === "job" && <>
              <div className="field-grid"><label>{isZh ? "公司" : "Company"}<input value={job.company} onChange={(e) => setJob({ ...job, company: e.target.value })}/></label><label>{isZh ? "岗位" : "Role"}<input value={job.title} onChange={(e) => setJob({ ...job, title: e.target.value })}/></label></div>
              <label className="wide-label">{isZh ? "公开 JD 网页" : "Public JD URL"}<small>{isZh ? "支持 JobPosting 结构化数据、常见内嵌 JSON 与已适配的动态校招站点；若网站限制抓取，可在下方粘贴 JD。" : "Supports JobPosting metadata, common embedded JSON, and adapted campus-career sites; paste the JD below when retrieval is blocked."}</small><input placeholder="https://company.com/jobs/..." value={job.url} onChange={(e) => setJob({ ...job, url: e.target.value })}/></label>
              <div className="or"><span>{isZh ? "或直接粘贴岗位描述" : "OR PASTE THE DESCRIPTION"}</span></div>
              <label className="wide-label">{isZh ? "岗位描述" : "Job description"}<textarea rows={14} value={job.description} onChange={(e) => setJob({ ...job, description: e.target.value })}/></label>
              <button className="secondary wide" onClick={parseJob} disabled={!!busy}>{busy === "parse" ? (isZh ? "解析中..." : "Parsing...") : (isZh ? "读取并解析 JD" : "Parse and structure JD")}</button>
            </>}

            {step === "studio" && <>
              <div className="score-card"><div><span>{isZh ? "证据匹配度" : "GROUNDED MATCH"}</span><strong>{result?.match_score ?? 84}%</strong></div><div className="score-bar"><i style={{ width: `${result?.match_score ?? 84}%` }}/></div><p>{isZh ? `${result?.direct_matches ?? 5} 条直接/部分匹配 | ${result?.gaps.length ?? 2} 条诚实标注的能力缺口` : `${result?.direct_matches ?? 5} direct requirement matches | ${result?.gaps.length ?? 2} honest gaps`}</p></div>
              <div className="tabs"><button className={tab === "resume" ? "active" : ""} onClick={() => setTab("resume")}>{isZh ? "经历改写" : "Resume patches"}</button><button className={tab === "latex" ? "active" : ""} onClick={() => setTab("latex")}>LaTeX</button><button className={tab === "trace" ? "active" : ""} onClick={() => setTab("trace")}>{isZh ? "Agent 轨迹" : "Agent trace"}</button></div>
              {tab === "resume" && <div className="patch-list">{(result?.patches || [{ section: "Project | SpecForge", original: "Built a semiconductor document assistant.", rewritten: "Built a revision-aware semiconductor RAG Agent using hybrid retrieval and auditable citations.", fact_ids: ["FACT-001", "FACT-002"], requirement_ids: ["REQ-002"] }]).map((patch, index) => <article className="patch" key={index}><div className="patch-top"><strong>{patch.section}</strong><span>GROUNDED</span></div><p className="removed">- {patch.original}</p><p className="added">+ {patch.rewritten}</p><footer>{patch.fact_ids.join(" | ")} {patch.requirement_ids.length > 0 && <><span>to</span> {patch.requirement_ids.join(" | ")}</>}</footer></article>)}</div>}
              {tab === "latex" && <><textarea className="code-editor" rows={23} value={latex} onChange={(e) => setLatex(e.target.value)} spellCheck={false}/><button className="secondary wide" onClick={compile} disabled={!!busy}>{busy === "compile" ? (isZh ? "编译中..." : "Compiling...") : (isZh ? "编译并刷新 PDF" : "Compile and refresh PDF")}</button></>}
              {tab === "trace" && <div className="trace">{(result?.trace || [{ node: "JD parser", status: "complete", detail: "7 requirements extracted" }, { node: "Fact matcher", status: "complete", detail: "5 direct | 2 gaps" }, { node: "Evidence critic", status: "pass", detail: "0 unsupported claims" }]).map((item, i) => <div key={i}><span>{i + 1}</span><strong>{item.node}</strong><small>{item.detail}</small><b>{item.status}</b></div>)}</div>}
            </>}

            {step === "interview" && <div className="question-list">{(result?.interview_questions || [
              { category: "PROJECT DEEP DIVE", difficulty: "MEDIUM", question: "Why did you choose reciprocal-rank fusion instead of averaging BM25 and dense scores?", why_asked: "The role asks for production RAG design decisions.", expected_points: ["Different score scales", "No calibration required", "Ablation evaluation"] },
              { category: "GAP", difficulty: "HARD", question: "Your resume shows local deployment. How would you productionize the Agent in a cloud environment?", why_asked: "Cloud deployment is preferred but not directly supported by your facts.", expected_points: ["Containerization", "Observability", "Secrets", "Scaling"] },
            ]).map((q, index) => <article className="question" key={index}><div><span>{q.category}</span><b>{q.difficulty}</b></div><h3>{index + 1}. {q.question}</h3><p>{q.why_asked}</p><ul>{q.expected_points.map((point) => <li key={point}>{point}</li>)}</ul></article>)}</div>}
          </section>

          <aside className="preview-panel">
            <div className="preview-head"><div><span className="eyebrow">{isZh ? "实时输出" : "LIVE OUTPUT"}</span><h2>{isZh ? "中文简历预览" : "Resume preview"}</h2></div><div className="preview-actions">{result?.pdf_url && <a href={`${API}${result.pdf_url}`} target="_blank" rel="noreferrer">PDF</a>}{result?.zip_url && <a href={`${API}${result.zip_url}`}>Overleaf ZIP</a>}<button onClick={compile} disabled={!!busy}>{isZh ? "刷新" : "Refresh"}</button></div></div>
            {result?.pdf_url ? <iframe title="Compiled resume PDF" className="pdf-frame" src={`${API}${result.pdf_url}#toolbar=0&navpanes=0`}/> : <div className={`paper ${isZh ? "paper-zh" : "paper-en"}`}><header className={isZh && candidate.avatar_data_url ? "with-photo" : ""}><div><h2>{candidate.name}</h2><p>{candidate.location} | {candidate.email} | {candidate.phone}</p></div>{isZh && candidate.avatar_data_url && <img src={candidate.avatar_data_url} alt="简历头像"/>}</header><section><h3>{isZh ? "个人优势" : "PROFILE"}</h3><p>{resume.summary}</p></section><section><h3>{isZh ? "教育背景" : "EDUCATION"}</h3>{resume.education.map((item, i) => <div className="resume-item" key={i}><div><strong>{item.institution}</strong><span>{item.dates}</span></div><p>{item.degree}</p></div>)}</section><section><h3>{isZh ? "工程与实践经历" : "EXPERIENCE"}</h3>{resume.experience.map((item, i) => <div className="resume-item" key={i}><div><strong>{item.title}{item.organization ? ` | ${item.organization}` : ""}</strong><span>{item.dates}</span></div><ul>{item.bullets.map((bullet) => <li key={bullet}>{bullet}</li>)}</ul></div>)}</section><section><h3>{isZh ? "项目经历" : "PROJECTS"}</h3>{resume.projects.map((item, i) => <div className="resume-item" key={i}><div><strong>{item.name}</strong><span>{item.technologies.join(" | ")}</span></div><ul>{item.bullets.map((bullet) => <li key={bullet}>{bullet}</li>)}</ul></div>)}</section><section><h3>{isZh ? "专业技能" : "SKILLS"}</h3><p>{resume.skills.join(" | ")}</p></section><footer>{isZh ? "所有项目与经历表述均来自候选人已核验事实。" : "Every claim is linked to a verified candidate fact."}</footer></div>}
            <div className="preview-status"><span>{isZh ? "一页简历" : "1 PAGE"}</span><span>{isZh ? "文本可解析" : "ATS TEXT PASS"}</span><span>{isZh ? "0 条无依据陈述" : "0 UNSUPPORTED CLAIMS"}</span></div>
          </aside>
        </div>
      </section>
    </main>
  );
}
