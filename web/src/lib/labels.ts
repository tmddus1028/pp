/** Plain-Korean labels for generated values. Source evidence text is never rewritten. */

// Practitioner terms: the users are patent attorneys.
const KR_KIND: Record<string, string> = {
  "29-1": "신규성 결여",
  "29-2": "진보성 결여",
  "29-3": "확대된 선출원",
  "29-4": "확대된 선출원",
  "32": "불특허사유",
  "36": "선출원주의 위반",
  "42": "기재불비",
  "42-3": "발명의 설명 기재불비",
  "42-4": "청구범위 기재불비",
  "45": "발명의 단일성 위반",
  "47-2": "신규사항 추가",
};

/** "특허법 제29조제2항" → 진보성 결여 · 특허법 제29조제2항. */
export function describeStatute(statute: string, objection = false) {
  const kr = statute.match(/제\s*(\d+)\s*조(?:\s*제\s*(\d+)\s*항)?/);
  if (kr) {
    const kind = KR_KIND[`${kr[1]}-${kr[2]}`] ?? KR_KIND[kr[1]] ?? "거절 이유";
    return { kind: objection ? "형식 지적" : kind, law: statute };
  }
  return { kind: objection ? "형식 지적" : "거절 이유", law: statute === "unknown" ? "법조항 확인 필요" : statute };
}

/** 1020190000844 → 10-2019-0000844, the form attorneys write. Other values pass through. */
export function applicationNo(n: string | null | undefined) {
  return n && /^\d{13}$/.test(n) ? `${n.slice(0, 2)}-${n.slice(2, 6)}-${n.slice(6)}` : (n ?? "");
}

/** Days until a YYYY-MM-DD deadline, counted in local calendar days. */
export function deadlineLabel(deadline: string | null, today = new Date()) {
  if (!deadline) return { text: "기한 없음", soon: false };
  const start = Date.UTC(today.getFullYear(), today.getMonth(), today.getDate());
  const days = Math.round((Date.parse(deadline) - start) / 86_400_000);
  if (days === 0) return { text: "오늘 마감", soon: true };
  return days > 0 ? { text: `${days}일 남음`, soon: days <= 14 } : { text: `${-days}일 지남`, soon: true };
}

export const CITATION_ROLE: Record<string, string> = {
  relied_upon: "거절 근거 문헌",
  supporting_evidence: "보조 근거 문헌",
  not_relied_upon: "참고 문헌",
};

export const CLAIM_ROLES = [
  ["direct", "거절된 청구항", "tone-direct"],
  ["dep", "함께 검토할 종속항", "tone-dep"],
  ["objected", "형식 지적 청구항", "tone-info"],
  ["canceled", "삭제된 청구항", "canceled"],
  ["other", "지적 없는 청구항", "other"],
] as const;

export function claimRole(claim: { status?: string; direct?: string[]; indirect?: string[]; objected?: string[] }) {
  if (claim.status === "canceled") return CLAIM_ROLES[3];
  if (claim.direct?.length) return CLAIM_ROLES[0];
  if (claim.indirect?.length) return CLAIM_ROLES[1];
  if (claim.objected?.length) return CLAIM_ROLES[2];
  return CLAIM_ROLES[4];
}

export function documentLabel(kind: string, filename: string) {
  if (kind === "office_action") return "의견제출통지서";
  if (kind === "patent") return "명세서와 청구범위";
  return "선행문헌 원문 · " + filename.replace(/\.[^.]+$/, "");
}
