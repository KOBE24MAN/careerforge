"use client";

/* eslint-disable @next/next/no-img-element -- Uploaded data URLs stay local and do not use an image proxy. */

import { type Candidate, type Provider, providerDefaults } from "./types";

type ProfileStepProps = {
  isZh: boolean;
  busy: string;
  provider: Provider;
  candidate: Candidate;
  factsConfirmed: boolean;
  onProviderChange: (provider: Provider) => void;
  onTestProvider: () => void;
  onCandidateChange: (candidate: Candidate) => void;
  onAvatarUpload: (file?: File) => void;
  onFactsChange: (facts: string) => void;
  onFactsConfirmedChange: (confirmed: boolean) => void;
};

export function ProfileStep({
  isZh,
  busy,
  provider,
  candidate,
  factsConfirmed,
  onProviderChange,
  onTestProvider,
  onCandidateChange,
  onAvatarUpload,
  onFactsChange,
  onFactsConfirmedChange,
}: ProfileStepProps) {
  return (
    <>
      <div className="provider-box">
        <div>
          <strong>{isZh ? "大模型服务" : "Model gateway"}</strong>
          <small>{isZh ? "默认离线运行，Key 仅保存在内存" : "Offline by default | key held in memory only"}</small>
        </div>
        <div className="provider-row">
          <select
            aria-label="Provider"
            value={provider.provider}
            onChange={(e) =>
              onProviderChange({
                ...provider,
                provider: e.target.value,
                ...providerDefaults[e.target.value],
              })
            }
          >
            <option value="offline">{isZh ? "离线（无需 API）" : "Offline (no API)"}</option>
            <option value="deepseek">DeepSeek</option>
            <option value="openai">OpenAI</option>
            <option value="openrouter">OpenRouter</option>
            <option value="custom">Custom</option>
          </select>
          <input
            type="password"
            aria-label="API key"
            placeholder="API key"
            disabled={provider.provider === "offline"}
            value={provider.api_key}
            onChange={(e) => onProviderChange({ ...provider, api_key: e.target.value })}
          />
          <button onClick={onTestProvider} disabled={!!busy}>
            {busy === "provider" ? (isZh ? "测试中" : "Testing") : isZh ? "测试" : "Test"}
          </button>
        </div>
        {provider.provider !== "offline" && (
          <label>
            {isZh ? "模型名称" : "Model name"}
            <input
              value={provider.model}
              onChange={(e) => onProviderChange({ ...provider, model: e.target.value })}
              placeholder={isZh ? "填写账户可用的模型名称" : "Enter a model available to your account"}
            />
          </label>
        )}
        {provider.provider === "custom" && (
          <label>
            Base URL
            <input
              value={provider.base_url}
              onChange={(e) => onProviderChange({ ...provider, base_url: e.target.value })}
              placeholder="https://your-provider.example/v1"
            />
          </label>
        )}
      </div>

      <h3 className="form-section-title">{isZh ? "基本信息" : "Personal details"}</h3>
      <div className="field-grid">
        <label>
          {isZh ? "姓名" : "Full name"}
          <input value={candidate.name} onChange={(e) => onCandidateChange({ ...candidate, name: e.target.value })} />
        </label>
        <label>
          {isZh ? "求职方向" : "Target role"}
          <input
            value={candidate.target_role}
            onChange={(e) => onCandidateChange({ ...candidate, target_role: e.target.value })}
          />
        </label>
        <label>
          {isZh ? "年龄" : "Age"}
          <input value={candidate.age} onChange={(e) => onCandidateChange({ ...candidate, age: e.target.value })} />
        </label>
        <label>
          {isZh ? "所在地（选填）" : "Location"}
          <input
            value={candidate.location}
            onChange={(e) => onCandidateChange({ ...candidate, location: e.target.value })}
          />
        </label>
        <label>
          {isZh ? "邮箱" : "Email"}
          <input
            type="email"
            value={candidate.email}
            onChange={(e) => onCandidateChange({ ...candidate, email: e.target.value })}
          />
        </label>
        <label>
          {isZh ? "电话" : "Phone"}
          <input
            inputMode="tel"
            value={candidate.phone}
            onChange={(e) => onCandidateChange({ ...candidate, phone: e.target.value })}
          />
        </label>
      </div>

      <h3 className="form-section-title">{isZh ? "教育信息" : "Education"}</h3>
      <div className="field-grid">
        <label>
          {isZh ? "硕士学校" : "Graduate university"}
          <input value={candidate.school} onChange={(e) => onCandidateChange({ ...candidate, school: e.target.value })} />
        </label>
        <label>
          {isZh ? "硕士学历 / 学位" : "Graduate degree"}
          <input value={candidate.degree} onChange={(e) => onCandidateChange({ ...candidate, degree: e.target.value })} />
        </label>
        <label>
          {isZh ? "硕士专业" : "Graduate major"}
          <input value={candidate.major} onChange={(e) => onCandidateChange({ ...candidate, major: e.target.value })} />
        </label>
        <label>
          {isZh ? "硕士时间" : "Graduate dates"}
          <input
            value={candidate.graduation}
            onChange={(e) => onCandidateChange({ ...candidate, graduation: e.target.value })}
          />
        </label>
        <label>
          {isZh ? "本科学校" : "Undergraduate university"}
          <input
            value={candidate.undergraduate_school}
            onChange={(e) => onCandidateChange({ ...candidate, undergraduate_school: e.target.value })}
          />
        </label>
        <label>
          {isZh ? "本科学历 / 学位" : "Undergraduate degree"}
          <input
            value={candidate.undergraduate_degree}
            onChange={(e) => onCandidateChange({ ...candidate, undergraduate_degree: e.target.value })}
          />
        </label>
        <label>
          {isZh ? "本科专业" : "Undergraduate major"}
          <input
            value={candidate.undergraduate_major}
            onChange={(e) => onCandidateChange({ ...candidate, undergraduate_major: e.target.value })}
          />
        </label>
        <label>
          {isZh ? "本科时间" : "Undergraduate dates"}
          <input
            value={candidate.undergraduate_graduation}
            onChange={(e) => onCandidateChange({ ...candidate, undergraduate_graduation: e.target.value })}
          />
        </label>
      </div>

      <div className="avatar-upload">
        <div className="avatar-preview">
          {candidate.avatar_data_url ? (
            <img src={candidate.avatar_data_url} alt={isZh ? "已上传的简历头像" : "Uploaded resume avatar"} />
          ) : (
            <span>{isZh ? "证件照" : "PHOTO"}</span>
          )}
        </div>
        <div className="avatar-copy">
          <strong>{isZh ? "中文简历头像" : "Chinese resume avatar"}</strong>
          <small>
            {isZh
              ? "建议正面证件照、纯色背景；JPG / PNG / WebP，小于 4 MB。英文简历不会使用头像。"
              : "JPG / PNG / WebP, under 4 MB. Used only in the Chinese resume."}
          </small>
          <div className="avatar-actions">
            <label>
              {candidate.avatar_data_url ? (isZh ? "更换头像" : "Replace") : isZh ? "上传头像" : "Upload"}
              <input
                type="file"
                accept="image/png,image/jpeg,image/webp"
                onChange={(event) => onAvatarUpload(event.target.files?.[0])}
              />
            </label>
            {candidate.avatar_data_url && (
              <button type="button" onClick={() => onCandidateChange({ ...candidate, avatar_data_url: "" })}>
                {isZh ? "移除" : "Remove"}
              </button>
            )}
          </div>
        </div>
      </div>

      <label className="wide-label">
        {isZh ? "经历事实库" : "Experience bank"}
        <small>
          {isZh
            ? "每行一条可核验事实（可选前缀如 FACT-001:）。Agent 可以优化表达，但不会新增未经确认的技术、指标或成果。"
            : "One verified fact per line (optional prefix like FACT-001:). The Agent may reframe confirmed facts, never invent new claims."}
        </small>
        <textarea rows={10} value={candidate.facts} onChange={(e) => onFactsChange(e.target.value)} />
      </label>

      <label className="fact-confirm">
        <input
          type="checkbox"
          checked={factsConfirmed}
          onChange={(e) => onFactsConfirmedChange(e.target.checked)}
        />
        <span>
          {isZh
            ? "我已核对上述经历、公司、时间和指标，确认可以在面试中解释。"
            : "I have checked these facts and can explain them in an interview."}
        </span>
      </label>
    </>
  );
}
