export type Provider = {
  provider: string;
  model: string;
  base_url: string;
  api_key: string;
};

export type ResumeLanguage = "en" | "zh";

export type Candidate = {
  name: string;
  email: string;
  phone: string;
  location: string;
  age: string;
  target_role: string;
  school: string;
  degree: string;
  major: string;
  graduation: string;
  undergraduate_school: string;
  undergraduate_degree: string;
  undergraduate_major: string;
  undergraduate_graduation: string;
  facts: string;
  avatar_data_url: string;
};

export type Job = {
  company: string;
  title: string;
  url: string;
  description: string;
};

export type ParsedJD = {
  summary?: string;
  requirements?: {
    requirement_id: string;
    text: string;
    priority: string;
    keywords?: string[];
  }[];
  responsibilities?: string[];
  keywords?: string[];
  company?: string;
  title?: string;
  description: string;
  source?: string;
  warning?: string;
};

export type Patch = {
  section: string;
  original: string;
  rewritten: string;
  fact_ids: string[];
  requirement_ids: string[];
};

export type Question = {
  category: string;
  difficulty: string;
  question: string;
  why_asked: string;
  expected_points: string[];
};

export type ResumeDoc = {
  summary: string;
  education: { institution: string; degree: string; dates: string }[];
  experience: { title: string; organization: string; dates: string; bullets: string[] }[];
  projects: { name: string; technologies: string[]; bullets: string[] }[];
  skills: string[];
};

export type CompileArtifacts = {
  artifact_id: string;
  pdf_url?: string;
  tex_url: string;
  zip_url: string;
  compile_warning?: string | null;
};

export type GenerateResult = {
  application_id: string;
  match_score: number;
  direct_matches: number;
  gaps: string[];
  patches: Patch[];
  resume: ResumeDoc;
  interview_questions: Question[];
  latex_source: string;
  artifact_id?: string;
  pdf_url?: string | null;
  tex_url?: string;
  zip_url?: string;
  compile_warning?: string | null;
  critic_rejected?: number;
  trace: { node: string; status: string; detail: string }[];
  resume_language?: ResumeLanguage;
};

export const providerDefaults: Record<string, { model: string; base_url: string }> = {
  offline: { model: "offline", base_url: "" },
  deepseek: { model: "deepseek-v4-flash", base_url: "https://api.deepseek.com" },
  openai: { model: "", base_url: "https://api.openai.com/v1" },
  openrouter: { model: "", base_url: "https://openrouter.ai/api/v1" },
  custom: { model: "", base_url: "" },
};

export const demoResume: ResumeDoc = {
  summary: "Fictional candidate demonstrating Python retrieval services and evidence checks. Replace with your verified experience.",
  education: [{ institution: "Example University", degree: "Master of Software Engineering", dates: "" }],
  experience: [],
  projects: [
    {
      name: "Evidence Search Demo",
      technologies: ["Python", "FastAPI"],
      bullets: [
        "Built a retrieval service with citations to source documents.",
        "Added deterministic tests for missing evidence and malformed input.",
      ],
    },
  ],
  skills: ["Python", "FastAPI", "Testing", "Docker"],
};

export const demoResumeZh: ResumeDoc = {
  summary: "虚构候选人示例：使用 Python、FastAPI 和自动化测试构建带有来源引用的检索服务。使用前请替换为本人已核验的经历。",
  education: [{ institution: "示例大学", degree: "软件工程硕士", dates: "" }],
  experience: [],
  projects: [
    {
      name: "证据检索演示（虚构示例）",
      technologies: ["Python", "FastAPI"],
      bullets: [
        "构建带有原文引用的文档检索服务。",
        "为证据缺失和输入格式异常编写确定性测试。",
      ],
    },
  ],
  skills: ["Python", "FastAPI", "自动化测试", "Docker"],
};

export const demoLatex = String.raw`\documentclass[10pt,a4paper]{article}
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

export const demoLatexZh = String.raw`\documentclass[10pt,a4paper,fontset=fandol]{ctexart}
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

export const defaultCandidate: Candidate = {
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

export const defaultJob: Job = {
  company: "目标公司",
  title: "AI Infra 工程师",
  url: "",
  description: "负责模型训练与评测基础设施、数据生产链路、自动化测试和服务稳定性建设，要求具备 Python、Linux、模型实验、数据处理、接口开发及问题定位能力。",
};

const EXPLICIT_FACT_ID_RE = /^(?:\[([A-Za-z0-9_-]{1,32})\]|([A-Za-z0-9_-]*\d[A-Za-z0-9_-]*))[:：]\s+(.+)$/;

function stableFactHash(text: string): string {
  // FNV-1a 32-bit hash over normalized claim text so inserting or reordering lines
  // keeps existing fact IDs stable across edits.
  let hash = 0x811c9dc5;
  const normalized = text.trim().toLowerCase().replace(/\s+/g, " ");
  for (let i = 0; i < normalized.length; i++) {
    hash ^= normalized.charCodeAt(i);
    hash = Math.imul(hash, 0x01000193);
  }
  return (hash >>> 0).toString(16).padStart(8, "0");
}

export function parseFacts(text: string) {
  const seen = new Map<string, number>();
  return text
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean)
    .map((line) => {
      const explicit = line.match(EXPLICIT_FACT_ID_RE);
      const explicitId = explicit ? explicit[1] || explicit[2] : null;
      const baseId = explicitId || `FACT-${stableFactHash(line)}`;
      const claim = explicit ? explicit[3].trim() : line;
      const count = (seen.get(baseId) ?? 0) + 1;
      seen.set(baseId, count);
      const fact_id = count === 1 ? baseId : `${baseId}-${count}`;
      return { fact_id, claim, verified: true };
    });
}
