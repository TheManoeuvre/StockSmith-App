import { useState } from "react";
import { copyText } from "../../lib/clipboard";
import { separateFiles } from "../../lib/personalization";

/** An uploaded file as a small picture, loaded from its link and never saved by StockSmith.
 *  Clicking it copies the link; anything that won't load as an image is a box marked "file". */
function FileThumbnail({ url, index, linked }: { url: string; index: number; linked: boolean }) {
  const [failed, setFailed] = useState(false);
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    await copyText(url);
    setCopied(true);
    setTimeout(() => setCopied(false), 1200);
  };
  return (
    <span className="flex shrink-0 flex-col items-center">
      <button type="button" onClick={copy} aria-label={`Copy link to file ${index}`} title="Copy link">
        {failed ? (
          <span className="flex h-10 w-10 items-center justify-center rounded border border-slate-200">file</span>
        ) : (
          <img
            src={url}
            alt={`file ${index}`}
            loading="lazy"
            referrerPolicy="no-referrer"
            onError={() => setFailed(true)}
            className="h-10 w-10 max-w-none rounded border border-slate-200 object-cover"
          />
        )}
      </button>
      <span className="text-[10px] leading-tight" aria-live="polite">
        {copied ? (
          <span className="text-green-600">Copied</span>
        ) : linked ? (
          <a href={url} target="_blank" rel="noreferrer" title="Open full size" className="text-blue-600 underline">
            #{index}
          </a>
        ) : (
          `#${index}`
        )}
      </span>
    </span>
  );
}

/** Buyer personalisation: their text, then any uploaded files as a row of numbered thumbnails.
 *  Pass linked={false} inside a picker option, where the numbers shouldn't open anything. */
export function PersonalisationText({ text, linked = true }: { text: string; linked?: boolean }) {
  const { text: words, files } = separateFiles(text);
  return (
    <span className="flex flex-col gap-1">
      {words && <span>{words}</span>}
      {files.length > 0 && (
        <span className="flex gap-1">
          {files.map((url, i) => (
            <FileThumbnail key={url + i} url={url} index={i + 1} linked={linked} />
          ))}
        </span>
      )}
    </span>
  );
}
