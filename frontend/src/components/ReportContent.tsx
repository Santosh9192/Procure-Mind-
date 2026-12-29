import { Fragment } from "react";

/** Small, safe renderer for the Markdown-like report content the backend generates. */
export function ReportContent({ content }: { content: string }) {
  const lines = content.split("\n");
  const blocks: React.ReactNode[] = [];
  let listItems: string[] = [];

  const flushList = () => {
    if (listItems.length === 0) return;
    blocks.push(
      <ul key={`ul-${blocks.length}`}>
        {listItems.map((item, index) => (
          <li key={index}>{item}</li>
        ))}
      </ul>,
    );
    listItems = [];
  };

  lines.forEach((rawLine, index) => {
    const line = rawLine.trimEnd();
    if (line.startsWith("- ")) {
      listItems.push(line.slice(2));
      return;
    }
    flushList();
    if (!line.trim()) return;
    if (line.startsWith("### ")) {
      blocks.push(
        <h3 key={`h3-${index}`} className="flex flex-wrap items-center gap-2">
          {line.slice(4)}
        </h3>,
      );
    } else if (line.startsWith("## ")) {
      blocks.push(<h2 key={`h2-${index}`}>{line.slice(3)}</h2>);
    } else if (line.startsWith("# ")) {
      blocks.push(<h1 key={`h1-${index}`}>{line.slice(2)}</h1>);
    } else {
      blocks.push(<p key={`p-${index}`}>{line}</p>);
    }
  });
  flushList();

  return <div className="prose-report max-w-none">{blocks.map((block, index) => <Fragment key={index}>{block}</Fragment>)}</div>;
}
