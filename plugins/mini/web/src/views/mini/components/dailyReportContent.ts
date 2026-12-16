import DOMPurify from "dompurify";

// 日报与任务说明共用基础排版过滤；不引入附件、图片或外部资源。
export function reportHtml(
  value: string | null | undefined,
  isHtml = false,
): string {
  const content = value || "";
  const html =
    isHtml || /^\s*<(p|h[1-6]|ul|ol|blockquote)(\s|>)/i.test(content)
      ? content
      : content
          .split(/\r?\n/)
          .map((line) => {
            const element = document.createElement("p");
            element.textContent = line;
            return element.outerHTML;
          })
          .join("");
  const sanitized = DOMPurify.sanitize(html, {
    ALLOWED_TAGS: [
      "p",
      "br",
      "span",
      "strong",
      "b",
      "em",
      "i",
      "u",
      "s",
      "h1",
      "h2",
      "h3",
      "h4",
      "h5",
      "h6",
      "ul",
      "ol",
      "li",
      "blockquote",
    ],
    ALLOWED_ATTR: ["style"],
  });
  const element = document.createElement("div");
  element.innerHTML = sanitized;
  const styles = new Set([
    "color",
    "background-color",
    "font-size",
    "text-align",
    "text-indent",
    "padding-left",
    "line-height",
  ]);
  element.querySelectorAll<HTMLElement>("[style]").forEach((node) => {
    Array.from(node.style).forEach((property) => {
      if (!styles.has(property)) node.style.removeProperty(property);
    });
    if (!node.style.length) node.removeAttribute("style");
  });
  return element.innerHTML;
}

export function reportText(value: string | null | undefined): string {
  const element = document.createElement("div");
  element.innerHTML = reportHtml(value).replace(
    /<\/(p|h[1-6]|li|blockquote)>|<br\s*\/?>/gi,
    "\n",
  );
  return element.textContent?.trim() || "";
}
