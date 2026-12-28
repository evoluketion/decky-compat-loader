import { DialogBody, DialogButton, DialogHeader, Field, Focusable, ModalRoot, Spinner, showModal } from "@decky/ui";
import { Token, Tokens, marked } from "marked";
import { ReactNode, useEffect, useState } from "react";
import { NotedRelease, ReleaseNotes, getReleaseNotes } from "./backend";

/** One line of notes. `size` is its length in characters, for splitting long notes into focusable parts. */
interface Line {
  node: ReactNode;
  size: number;
  heading?: boolean;
}

const PART_SIZE = 500;
const PART_LINES = 8;
const code = { fontFamily: "monospace", fontSize: "0.92em" };
const ENTITIES: Record<string, string> = { amp: "&", lt: "<", gt: ">", quot: '"', "#39": "'", nbsp: " " };

const decode = (text: string) => text.replace(/&(amp|lt|gt|quot|#39|nbsp);/g, (_, name) => ENTITIES[name]);

/** A bare link's text: #24 for an issue or pull request, the versions for a comparison, else the link itself. */
function linkText(href: string): string {
  const numbered = href.match(/\/(?:pull|pulls|issues)\/(\d+)$/);
  if (numbered) return `#${numbered[1]}`;
  const compared = href.match(/\/compare\/([^/]+)$/);
  if (compared) return compared[1];
  return href.replace(/^https?:\/\//, "");
}

// Links and images are shown as text: there is nowhere good to open them from game mode
function inline(tokens: Token[] | undefined): ReactNode[] {
  return (tokens ?? []).map((token, i) => {
    switch (token.type) {
      case "strong":
        return <b key={i}>{inline(token.tokens)}</b>;
      case "em":
        return <i key={i}>{inline(token.tokens)}</i>;
      case "del":
        return <s key={i}>{inline(token.tokens)}</s>;
      case "codespan":
        return <span key={i} style={code}>{token.text}</span>;
      case "br":
        return <br key={i} />;
      case "link":
        return token.text === token.href ? linkText(token.href) : <span key={i}>{inline(token.tokens)}</span>;
      case "html":
        return /^<br/i.test(token.raw) ? <br key={i} /> : null;
      case "image":
      case "checkbox":
        return null;
      default: {
        const { tokens: nested, text } = token as Tokens.Generic;
        return nested ? <span key={i}>{inline(nested)}</span> : decode(text ?? "");
      }
    }
  });
}

/** Roughly how much text a token shows, without the links' addresses. */
const shownSize = (token: Token) => token.raw.replace(/\]\([^)]*\)|https?:\/\/\S+/g, "").length;

const isImageOnly = (token: Token) =>
  token.type === "paragraph" && !!token.tokens?.every((t) => t.type === "image" || !t.raw.trim());

/** Rows that only name a checksum or commit say nothing about what changed. */
const isHashRow = (row: Tokens.TableCell[]) => /\b[0-9a-f]{40,128}\W*$/i.test(row[row.length - 1]?.text ?? "");

function lines(tokens: Token[], depth = 0): Line[] {
  const indent = { paddingLeft: `${depth * 16}px` };
  const out: Line[] = [];
  for (const token of tokens) {
    switch (token.type) {
      case "heading":
        out.push({
          heading: true,
          size: token.text.length,
          node: <div style={{ ...indent, fontWeight: "bold", fontSize: token.depth < 3 ? "15px" : "14px" }}>{inline(token.tokens)}</div>,
        });
        break;
      case "list":
        (token as Tokens.List).items.forEach((item, i) => {
          const first = item.tokens.findIndex((t) => t.type === "text" || t.type === "paragraph");
          const bullet = token.ordered ? `${Number(token.start || 1) + i}.` : "•";
          const text = item.tokens[first] as Tokens.Text | undefined;
          if (text) {
            out.push({
              size: shownSize(text),
              node: (
                <div style={{ ...indent, display: "flex", gap: "8px" }}>
                  <span>{bullet}</span>
                  <span style={{ minWidth: 0 }}>{inline(text.tokens ?? [text])}</span>
                </div>
              ),
            });
          }
          out.push(...lines(item.tokens.filter((_, n) => n !== first), depth + 1));
        });
        break;
      case "table": {
        const { header, rows } = token as Tokens.Table;
        const kept = rows.filter((row) => !isHashRow(row));
        if (!kept.length) break;
        [header, ...kept].forEach((row, i) => {
          const cells = row.filter((cell) => cell.text.trim());
          out.push({
            size: cells.reduce((n, cell) => n + cell.text.length, 0),
            node: (
              <div style={{ ...indent, fontWeight: i ? undefined : "bold" }}>
                {cells.map((cell, n) => (
                  <span key={n}>
                    {n > 0 && " · "}
                    {inline(cell.tokens)}
                  </span>
                ))}
              </div>
            ),
          });
        });
        break;
      }
      case "code": {
        const rows = token.text.split("\n");
        for (let i = 0; i < rows.length; i += PART_LINES) {
          const text = rows.slice(i, i + PART_LINES).join("\n");
          out.push({ size: PART_SIZE, node: <div style={{ ...indent, ...code, whiteSpace: "pre-wrap" }}>{text}</div> });
        }
        break;
      }
      case "blockquote":
        out.push(...lines(token.tokens ?? [], depth + 1));
        break;
      case "html": {
        const text = decode(token.text.replace(/<[^>]*>/g, "")).trim();
        if (text) out.push({ size: text.length, node: <div style={indent}>{text}</div> });
        break;
      }
      case "paragraph":
      case "text":
        if (!isImageOnly(token)) out.push({ size: shownSize(token), node: <div style={indent}>{inline(token.tokens ?? [token])}</div> });
        break;
    }
  }
  return out;
}

/** Groups lines into parts small enough to fit on screen, starting a new one at each heading. */
function parts(all: Line[]): Line[][] {
  const out: Line[][] = [];
  let size = 0;
  for (const line of all) {
    const last = out[out.length - 1];
    // a heading stays with what follows it
    const onlyHeadings = last?.every((l) => l.heading);
    const full = last && (size + line.size > PART_SIZE || last.length >= PART_LINES);
    if (!last || (!onlyHeadings && (line.heading || full))) {
      out.push([line]);
      size = line.size;
    } else {
      last.push(line);
      size += line.size;
    }
  }
  return out;
}

function parse(body: string): Line[][] {
  try {
    return parts(lines(marked.lexer(body, { gfm: true, breaks: true })));
  } catch {
    return [[{ size: body.length, node: <div style={{ whiteSpace: "pre-wrap" }}>{body}</div> }]];
  }
}

function heading(release: NotedRelease): string {
  const date = release.published && new Date(release.published);
  const day = date && !isNaN(date.getTime()) ? date.toLocaleDateString([], { dateStyle: "medium" }) : null;
  const name = release.name && !release.name.includes(release.version) ? release.name : null;
  return [release.version + (release.prerelease ? " (pre-release)" : ""), name, day].filter(Boolean).join(" · ");
}

// Parts of one version read as one block. CSS Loader themes can draw a line under every Field whatever its
// bottomSeparator, some with !important, so the class is repeated to outrank them
const JOINED = "dcl-notes-joined";
const CONTINUED = "dcl-notes-continued";
const PART_STYLE = `
.${JOINED}.${JOINED}.${JOINED}.${JOINED}::after { display: none !important; }
.${JOINED}.${JOINED}.${JOINED}.${JOINED} { padding-bottom: 6px !important; }
.${CONTINUED}.${CONTINUED}.${CONTINUED}.${CONTINUED} { padding-top: 6px !important; }
`;

/** Classes for a part, by whether more of the same version comes before and after it. */
const partClass = (before: boolean, after: boolean) =>
  [before && CONTINUED, after && JOINED].filter(Boolean).join(" ");

// Every part is focusable, since the D-pad only scrolls the window by moving between focusable things
function ReleaseSection({ release }: { release: NotedRelease }) {
  const [body] = useState(() => parse(release.body));
  const shown = body.length ? body : [[{ size: 0, node: "No release notes for this version." }]];
  return (
    <>
      {shown.map((part, i) => (
        <Field
          key={i}
          className={partClass(i > 0, i < shown.length - 1 || release.cut)}
          focusable
          label={i === 0 ? heading(release) : undefined}
          bottomSeparator={i === shown.length - 1 && !release.cut ? "standard" : "none"}
          childrenLayout="below"
        >
          <div style={{ fontSize: "13px", lineHeight: 1.4, overflowWrap: "anywhere", width: "100%" }}>
            {part.map((line, n) => (
              <div key={n} style={{ marginTop: n ? "4px" : 0 }}>
                {line.node}
              </div>
            ))}
          </div>
        </Field>
      ))}
      {release.cut && (
        <Field className={partClass(true, false)} focusable bottomSeparator="standard" description="These notes are long. The rest is on the release page." />
      )}
    </>
  );
}

function summary(notes: ReleaseNotes, to: string): string {
  if (notes.error) return `Could not load the release notes: ${notes.error}. You can still update.`;
  if (!notes.releases.length) return "No release notes found.";
  if (notes.older) return `${to} is not newer than the installed ${notes.current}.`;
  if (!notes.current) return `The installed version is unknown, so only ${to} is shown.`;
  const count = notes.releases.length;
  const text = count === 1 ? `What changed since ${notes.current}` : `${count} versions since ${notes.current}, newest first`;
  return notes.complete ? text : `${text}. ${notes.current} isn't in the release list, so some changes may be missing.`;
}

function UpdateModal({
  closeModal,
  notesKey,
  label,
  to,
  onUpdate,
}: {
  closeModal?: () => void;
  notesKey: string;
  label: string;
  to: string;
  onUpdate: () => void;
}) {
  const [notes, setNotes] = useState<ReleaseNotes | null>(null);
  useEffect(() => {
    let open = true;
    getReleaseNotes(notesKey)
      .catch((e): ReleaseNotes => ({ releases: [], complete: true, older: false, current: null, error: String(e) }))
      .then((result) => open && setNotes(result));
    return () => {
      open = false;
    };
  }, [notesKey]);

  return (
    <ModalRoot closeModal={closeModal} onCancel={closeModal}>
      <DialogHeader>{`Update ${label} to ${to}`}</DialogHeader>
      <DialogBody>
        <style>{PART_STYLE}</style>
        {/* above the notes, so updating never means moving through all of them first */}
        <Focusable style={{ display: "flex", gap: "8px", marginBottom: "12px" }} flow-children="row">
          <DialogButton
            onClick={() => {
              closeModal?.();
              onUpdate();
            }}
          >
            Update
          </DialogButton>
          <DialogButton onClick={closeModal}>Cancel</DialogButton>
        </Focusable>
        {notes ? (
          <>
            <div style={{ fontSize: "13px", opacity: 0.8, marginBottom: "4px" }}>{summary(notes, to)}</div>
            {notes.releases.map((release) => (
              <ReleaseSection key={release.tag} release={release} />
            ))}
          </>
        ) : (
          <Spinner style={{ width: "24px", height: "24px" }} />
        )}
      </DialogBody>
    </ModalRoot>
  );
}

/** Shows what changed since the installed version; `onUpdate` runs only when the user confirms there. */
export const showUpdate = (notesKey: string, label: string, to: string, onUpdate: () => void) =>
  showModal(<UpdateModal notesKey={notesKey} label={label} to={to} onUpdate={onUpdate} />);
