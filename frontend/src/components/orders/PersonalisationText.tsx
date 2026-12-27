import { useState } from "react";
import { separateFiles } from "../../lib/personalization";

/** An uploaded file as a small picture, loaded from its link and never saved by StockSmith.
 *  Anything that won't load as an image stays as "file N". */
function FileThumbnail({ url, index, linked }: { url: string; index: number; linked: boolean }) {
  const [failed, setFailed] = useState(false);
  const content = (
    <>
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
      <span className="text-[10px] leading-tight">#{index}</span>
    </>
  );
  const layout = "flex shrink-0 flex-col items-center";
  if (!linked) return <span className={layout}>{content}</span>;
  return (
    <a href={url} target="_blank" rel="noreferrer" title={url} className={`${layout} text-blue-600`}>
      {content}
    </a>
  );
}

/** Buyer personalisation: their text, then any uploaded files as a row of numbered thumbnails.
 *  Pass linked={false} inside something already clickable, such as a picker option. */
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
