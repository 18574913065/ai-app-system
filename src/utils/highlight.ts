const SHIKI_LANGS = [
  "javascript",
  "typescript",
  "json",
  "python",
  "bash",
  "sql",
  "vue",
  "html",
  "css",
  "markdown",
  "yaml",
  "java",
  "go",
  "c",
  "cpp",
  "text"
] as const;

const LANG_ALIASES: Record<string, string> = {
  js: "javascript",
  jsx: "javascript",
  ts: "typescript",
  tsx: "typescript",
  py: "python",
  sh: "bash",
  shell: "bash",
  zsh: "bash",
  yml: "yaml",
  md: "markdown",
  csharp: "c",
  "c++": "cpp"
};

let highlighterPromise: Promise<import("shiki").Highlighter> | null = null;

function getHighlighter(): Promise<import("shiki").Highlighter> {
  if (!highlighterPromise) {
    highlighterPromise = import("shiki").then(({ createHighlighter }) =>
      createHighlighter({
        themes: ["github-light", "github-dark"],
        langs: [...SHIKI_LANGS]
      })
    );
  }
  return highlighterPromise;
}

/** 用 Shiki 高亮代码块；失败时返回 null，由调用方保留原始渲染。 */
export async function highlightCode(
  code: string,
  language: string
): Promise<string | null> {
  try {
    const highlighter = await getHighlighter();
    const normalized = LANG_ALIASES[language] ?? language;
    const lang = (SHIKI_LANGS as readonly string[]).includes(normalized)
      ? normalized
      : "text";
    return highlighter.codeToHtml(code, {
      lang,
      themes: { light: "github-light", dark: "github-dark" },
      defaultColor: false
    });
  } catch {
    return null;
  }
}
