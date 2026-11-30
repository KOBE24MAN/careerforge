"use client";

import { type GenerateResult } from "./types";

type InterviewStepProps = {
  isZh: boolean;
  result: GenerateResult | null;
};

export function InterviewStep({ isZh, result }: InterviewStepProps) {
  if (!result) {
    return (
      <div className="question-list">
        <article className="question">
          <div>
            <span>{isZh ? "待生成" : "PENDING"}</span>
          </div>
          <h3>{isZh ? "尚未生成岗位面试题库" : "No interview kit generated yet"}</h3>
          <p>
            {isZh
              ? "请先在第 01 步确认个人事实并点击“生成定制简历”，系统会基于已匹配证据与能力缺口生成针对性面试题。"
              : "Confirm your facts in step 01 and generate an application pack to build role-specific and gap-handling interview questions."}
          </p>
        </article>
      </div>
    );
  }

  return (
    <div className="question-list">
      {result.interview_questions.map((question, index) => (
        <article className="question" key={`${question.question}-${index}`}>
          <div>
            <span>{question.category}</span>
            <b>{question.difficulty}</b>
          </div>
          <h3>
            {index + 1}. {question.question}
          </h3>
          <p>{question.why_asked}</p>
          <ul>
            {question.expected_points.map((point) => (
              <li key={point}>{point}</li>
            ))}
          </ul>
        </article>
      ))}
    </div>
  );
}
