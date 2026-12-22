/** 번호 모양의 입력만 숫자로 검색한다. 조회 여부는 각 화면에서 정한다. */
export function parseCustomerQuery(query: string) {
  const text = query.trim();
  const digits = query.replace(/\D/g, "");
  const isNumber = text !== "" && /^[\d\s-]+$/.test(text);
  return { digits, isNumber, term: isNumber ? digits : text };
}
