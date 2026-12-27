// Etsy returns buyer-entered personalization HTML-escaped ("Pippa&#39;s Library"), and
// file-upload answers as bare image URLs. Both are stored verbatim in
// order_lines.variation_text, so we tidy them up for display here.

const NAMED_ENTITIES: Record<string, string> = {
  amp: "&",
  lt: "<",
  gt: ">",
  quot: '"',
  apos: "'",
  nbsp: " ",
};

export function decodeHtmlEntities(text: string): string {
  return text.replace(/&(?:#(\d+)|#x([0-9a-f]+)|([a-z]+));/gi, (match, dec, hex, name) => {
    if (dec || hex) {
      const code = dec ? parseInt(dec, 10) : parseInt(hex, 16);
      try {
        return String.fromCodePoint(code);
      } catch {
        return match;
      }
    }
    return NAMED_ENTITIES[String(name).toLowerCase()] ?? match;
  });
}

export type PersonalizationPart = { kind: "text"; text: string } | { kind: "url"; url: string; index: number };

// Several links run together with commas are still separate files.
const URL_RE = /https?:\/\/(?:(?!,\s*https?:\/\/)[^\s;])+/g;

/** Splits decoded personalization into text and URL parts so URLs can render as a
 *  short placeholder ("file 1") instead of the full link. */
export function splitPersonalization(raw: string): PersonalizationPart[] {
  const text = decodeHtmlEntities(raw);
  const parts: PersonalizationPart[] = [];
  let last = 0;
  let index = 0;
  for (const m of text.matchAll(URL_RE)) {
    const start = m.index ?? 0;
    if (start > last) parts.push({ kind: "text", text: text.slice(last, start) });
    index += 1;
    parts.push({ kind: "url", url: m[0], index });
    last = start + m[0].length;
  }
  if (last < text.length) parts.push({ kind: "text", text: text.slice(last) });
  return parts;
}

/** The buyer's words and their uploaded files, apart: an entry that was only a file loses its
 *  label, and a link written inside a sentence is replaced by its number. */
export function separateFiles(raw: string): { text: string; files: string[] } {
  const files: string[] = [];
  const entries = decodeHtmlEntities(raw)
    .split(/;\s*/)
    .map((entry) => {
      const marked = entry.replace(URL_RE, (match) => {
        const url = match.replace(/,+$/, "");
        files.push(url);
        return `#${files.length}${match.slice(url.length)}`;
      });
      // Nothing left but "Label:" and the numbers: the thumbnails say it all.
      return marked !== entry && /^([^:#]*:)?[\s,]*(#\d+[\s,]*)+$/.test(marked) ? "" : marked;
    });
  return { text: entries.filter(Boolean).join("; "), files };
}

/** What to paste into a design: the buyer's words without the first "Label:" or any uploaded
 *  files. Empty when they sent only files. */
export function copyableWords(raw: string): string {
  return separateFiles(raw).text.replace(/^[^:]*:\s*/, "");
}
