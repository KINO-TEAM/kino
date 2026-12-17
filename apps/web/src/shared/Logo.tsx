// KINO 로고 시안(2026-12-17, 오현석). 원본: 현석님 KINO-logo/kino.svg. 색은 토큰으로 바꿔 쓴다.
// 브랜드 확정은 D12.
export function Logo({ height = 24 }: { height?: number }) {
  return (
    <svg className="logo" height={height} viewBox="-4 -4 258 72" role="img" aria-label="KINO">
      <path className="logo__mark" d="M0 0h17v27L42 0h22L35 31l30 33H42L17 36v28l-8-5-9 5z" />
      <g className="logo__text">
        <path d="M76 0h16v64H76zM108 64V0h15l32 39V0h16v64h-14l-33-40v40z" />
        <path
          fillRule="evenodd"
          d="M216 -1c20 0 34 14 34 33s-14 33-34 33-34-14-34-33 14-33 34-33Zm0 15c-10 0-17 7-17 18s7 18 17 18 17-7 17-18-7-18-17-18Z"
        />
      </g>
    </svg>
  );
}
