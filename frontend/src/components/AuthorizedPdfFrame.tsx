import { useEffect, useState } from "react";

import { fetchAuthorizedBlobUrl } from "../api/client";

interface AuthorizedPdfFrameProps {
  path: string;
  title: string;
  page?: number;
}

export default function AuthorizedPdfFrame({ path, title, page }: AuthorizedPdfFrameProps) {
  const [blobUrl, setBlobUrl] = useState<string>("");
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    let objectUrl = "";
    setBlobUrl("");
    setError("");

    fetchAuthorizedBlobUrl(path)
      .then((url) => {
        if (!active) {
          URL.revokeObjectURL(url);
          return;
        }
        objectUrl = url;
        setBlobUrl(url);
      })
      .catch((reason: unknown) => {
        if (!active) return;
        setError(reason instanceof Error ? reason.message : "Could not load PDF preview.");
      });

    return () => {
      active = false;
      if (objectUrl) {
        URL.revokeObjectURL(objectUrl);
      }
    };
  }, [path]);

  if (error) {
    return (
      <p className="notice notice-error" role="alert">
        {error}
      </p>
    );
  }

  if (!blobUrl) {
    return (
      <p className="notice" role="status">
        Loading PDF preview…
      </p>
    );
  }

  return <iframe className="cw-pdf-iframe" title={title} src={page ? `${blobUrl}#page=${page}` : blobUrl} />;
}
