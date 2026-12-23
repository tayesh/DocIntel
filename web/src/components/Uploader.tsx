"use client";

import React, { useRef, useState } from "react";
import { AlertCircle, CheckCircle2, FileUp, UploadCloud } from "lucide-react";

interface UploaderProps {
  onUploadComplete: () => void;
}

const ACCEPTED_EXTENSIONS = ".pdf,.jpg,.jpeg,.png,.tiff,.tif,.xlsx,.xls,.csv";

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export default function Uploader({ onUploadComplete }: UploaderProps) {
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [dragging, setDragging] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [uploadPct, setUploadPct] = useState(0);
  const [uploadBytesText, setUploadBytesText] = useState("");
  const [banner, setBanner] = useState<{
    type: "success" | "error";
    text: string;
  } | null>(null);

  const handleFiles = (fileList: FileList | null) => {
    if (!fileList || fileList.length === 0) return;
    const files = Array.from(fileList);

    const formData = new FormData();
    files.forEach((f) => formData.append("files", f));

    setUploading(true);
    setUploadPct(0);
    setBanner(null);

    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/documents");

    xhr.upload.onprogress = (ev) => {
      if (ev.lengthComputable) {
        const pct = Math.round((ev.loaded / ev.total) * 100);
        setUploadPct(pct);
        setUploadBytesText(`${formatBytes(ev.loaded)} / ${formatBytes(ev.total)}`);
      }
    };

    xhr.onload = () => {
      setUploading(false);
      if (inputRef.current) inputRef.current.value = "";
      try {
        const data = JSON.parse(xhr.responseText);
        if (xhr.status >= 200 && xhr.status < 300) {
          const docs = (data.documents || []) as Array<{
            fileName: string;
            rejected?: boolean;
            errorMessage?: string;
          }>;
          const rejected = docs.filter((d) => d.rejected);
          const accepted = docs.filter((d) => !d.rejected);

          if (rejected.length > 0 && accepted.length === 0) {
            setBanner({
              type: "error",
              text: `Blocked ${rejected.length} file(s): ${rejected[0].fileName} (${rejected[0].errorMessage})`,
            });
          } else if (rejected.length > 0) {
            setBanner({
              type: "error",
              text: `Queued ${accepted.length} file(s), blocked ${rejected.length} unsafe/invalid file(s).`,
            });
          } else {
            setBanner({
              type: "success",
              text: `Uploaded and queued ${accepted.length} file(s) for background processing.`,
            });
          }
          onUploadComplete();
        } else {
          setBanner({
            type: "error",
            text: data.error || "Upload failed.",
          });
        }
      } catch {
        setBanner({ type: "error", text: "Invalid server response during upload." });
      }
    };

    xhr.onerror = () => {
      setUploading(false);
      setBanner({ type: "error", text: "Network error during upload." });
    };

    xhr.send(formData);
  };

  return (
    <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          handleFiles(e.dataTransfer.files);
        }}
        onClick={() => !uploading && inputRef.current?.click()}
        className={`flex cursor-pointer flex-col items-center justify-center rounded-lg border-2 border-dashed px-6 py-8 text-center transition-colors ${
          dragging
            ? "border-indigo-500 bg-indigo-50/70"
            : "border-slate-300 bg-slate-50/50 hover:border-indigo-400 hover:bg-slate-50"
        } ${uploading ? "pointer-events-none opacity-75" : ""}`}
      >
        <input
          ref={inputRef}
          type="file"
          multiple
          accept={ACCEPTED_EXTENSIONS}
          className="hidden"
          onChange={(e) => handleFiles(e.target.files)}
        />
        <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-full bg-indigo-100 text-indigo-600">
          {uploading ? (
            <FileUp className="h-6 w-6 animate-bounce" />
          ) : (
            <UploadCloud className="h-6 w-6" />
          )}
        </div>
        <p className="text-sm font-semibold text-slate-800">
          {uploading
            ? `Uploading files... ${uploadPct}%`
            : "Drop financial documents here or click to browse"}
        </p>
        <p className="mt-1 text-xs text-slate-500">
          Supports multi-file upload: PDF (digital & scanned), JPG, PNG, TIFF, XLSX, XLS, CSV
        </p>

        {uploading && (
          <div className="mt-4 w-full max-w-md">
            <div className="h-2.5 w-full overflow-hidden rounded-full bg-slate-200">
              <div
                className="h-full rounded-full bg-indigo-600 transition-all duration-150"
                style={{ width: `${uploadPct}%` }}
              />
            </div>
            <p className="mt-1.5 text-xs font-medium text-slate-600">
              {uploadBytesText} ({uploadPct}%)
            </p>
          </div>
        )}
      </div>

      {banner && (
        <div
          className={`mt-3 flex items-center gap-2 rounded-lg border px-3.5 py-2.5 text-sm ${
            banner.type === "success"
              ? "border-emerald-200 bg-emerald-50 text-emerald-800"
              : "border-rose-200 bg-rose-50 text-rose-800"
          }`}
        >
          {banner.type === "success" ? (
            <CheckCircle2 className="h-4 w-4 shrink-0" />
          ) : (
            <AlertCircle className="h-4 w-4 shrink-0" />
          )}
          <span>{banner.text}</span>
        </div>
      )}
    </div>
  );
}
