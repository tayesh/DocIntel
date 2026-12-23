export interface ProgressInfo {
  stage: string;
  current: number;
  total: number;
  remaining: number;
  percent: number;
  itemsPerSec?: number | null;
  etaSeconds?: number | null;
  message: string;
}

export interface DocumentRecord {
  _id: string;
  fileName: string;
  fileType: string;
  fileSizeBytes: number;
  fileHash: string;
  storagePath: string;
  status: "queued" | "processing" | "completed" | "failed";
  pageCount?: number | null;
  sheetNames?: string[];
  invoiceCount: number;
  flaggedCount: number;
  extractedTextPreview?: string;
  securityChecks?: string[];
  warnings?: string[];
  errorCode?: string | null;
  errorMessage?: string | null;
  progress: ProgressInfo;
  processingHistory?: Array<{
    runAt: string;
    status: string;
    durationMs: number;
    stageTimings?: Record<string, number>;
    error?: string | null;
  }>;
  createdAt: string;
  updatedAt: string;
}

export interface LineItem {
  description?: string | null;
  quantity?: number | null;
  unit_price?: number | null;
  amount?: number | null;
}

export interface ValidationErrorItem {
  code: string;
  field: string;
  severity: "error" | "warning";
  message: string;
  expected?: string | number | null;
  actual?: string | number | null;
  relatedDocumentId?: string | null;
  relatedFileName?: string | null;
}

export interface ManualCorrectionEntry {
  editedAt: string;
  field: string;
  oldValue: unknown;
  newValue: unknown;
}

export interface InvoiceRecord {
  _id: string;
  documentId: string;
  fileName: string;
  sourceType: string;
  sourceLocation: {
    page?: number | string | null;
    sheet?: string | null;
    row?: number | null;
  };
  invoiceNumber?: string | null;
  normalizedInvoiceNumber?: string | null;
  dedupKey?: string | null;
  invoiceDate?: string | null;
  supplierName?: string | null;
  customerName?: string | null;
  currency?: string;
  subtotal?: number | null;
  tax?: number | null;
  total?: number | null;
  lineItems: LineItem[];
  extractionMethod?: string;
  confidence?: number;
  rawText?: string;
  validationErrors: ValidationErrorItem[];
  needsReview: boolean;
  manualCorrections?: ManualCorrectionEntry[];
  createdAt: string;
  updatedAt: string;
}

export interface CrossVerificationDiscrepancy {
  field: string;
  sourceValue: string | number | null;
  targetValue: string | number | null;
  difference: string | number | null;
}

export interface CrossVerificationRecord {
  _id: string;
  type: "pdf_vs_pdf" | "pdf_vs_excel";
  status: "matched" | "mismatch" | "missing_counterpart";
  invoiceNumber?: string | null;
  normalizedInvoiceNumber?: string | null;
  sourceInvoiceId?: string | null;
  sourceDocumentId?: string | null;
  sourceFileName?: string | null;
  sourceLocation?: unknown;
  targetInvoiceId?: string | null;
  targetDocumentId?: string | null;
  targetFileName?: string | null;
  targetLocation?: unknown;
  discrepancies: CrossVerificationDiscrepancy[];
  checkedAt?: string;
}
