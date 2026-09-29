const paths: Record<string, string> = {
  总: "M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z",
  市: "M4 20V11 M10 20V4 M16 20V9 M22 20V2",
  验: "M9 3h6 M10 3v6L4 19q-1 2 2 2h12q3 0 2-2L14 9V3 M8 14h8",
  购: "M4 17l5-5 4 3 7-10 M14 5h6v6 M3 3v18h18",
  上: "M12 3v13 M7 8l5-5 5 5 M4 16v5h16v-5",
  链: "M9 15l6-6 M8 16l-2 2a4 4 0 01-5-5l5-5a4 4 0 015 0 M16 8l2-2a4 4 0 015 5l-5 5a4 4 0 01-5 0",
  仓: "M3 8l9-5 9 5v12H3z M3 8h18 M9 20v-7h6v7",
  滚: "M20 8a9 9 0 10.5 7 M20 3v5h-5 M12 7v5l4 2",
  健: "M2 12h5l3-8 4 16 3-8h5",
  法: "M4 3h12l4 4v14H4z M15 3v5h5 M8 12h8 M8 16h6",
  群: "M21 3L3 10l7 3 3 7 8-17z M10 13L21 3",
};

export function NavIcon({ mark }: { mark: string }) {
  return <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.55" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={paths[mark] ?? paths.总} /></svg>;
}
