import { useState } from "react";
import { splitPersonalization } from "../../lib/personalization";

/** An uploaded file as a small picture, loaded from its link and never saved by StockSmith.
 *  Anything that won't load as an image stays as "file N". */
function FileThumbnail({ url, index, linked }: { url: string; index: number; linked: boolean }) {
  const [failed, setFailed] = useState(false);
  const content = failed ? (
    <>file {index}</>
  ) : (
    <img
      src={url}
      alt={`file ${index}`}
      loading="lazy"
      referrerPolicy="no-referrer"
      onError={() => setFailed(true)}
      className="h-12 w-12 rounded border border-slate-200 object-cover"
    />
  );
  if (!linked) return <span className="mx-0.5 inline-block align-middle">{content}</span>;
  return (
    <a
      href={url}
      target="_blank"
      rel="noreferrer"
      title={url}
      className="mx-0.5 inline-block align-middle text-blue-600 underline"
    >
      {content}
    </a>
  );
}

/** Buyer personalisation: their text, with uploaded files as thumbnails. Pass linked={false}
 *  inside something already clickable, such as a picker option. */
export function PersonalisationText({ text, linked = true }: { text: string; linked?: boolean }) {
  return (
    <span>
      {splitPersonalization(text).map((part, i) =>
        part.kind === "url" ? (
          <FileThumbnail key={part.url + i} url={part.url} index={part.index} linked={linked} />
        ) : (
          <span key={i}>{part.text}</span>
        ),
      )}
    </span>
  );
}
