export type CheckStatus = 'ok' | 'warning' | 'error';
export type ValidationStatus = 'ready' | 'attention';
export type ConfigStatus = 'loaded' | 'missing' | 'invalid';

export interface ResourceCheck {
  resource: string;
  locator: string;
  status: CheckStatus;
  message: string;
  access_mode?: string | null;
}

export interface KnowledgeBaseValidation {
  status: ValidationStatus;
  checks: ResourceCheck[];
  error_count: number;
  warning_count: number;
}

export interface KnowledgeBase {
  knowledge_base_id: string;
  display_name: string;
  path: string;
  raw_sources?: RawSourceConfig[];
  validation: KnowledgeBaseValidation;
}

export interface RawSourceConfig {
  id: string;
  adapter: 'git' | 'filesystem';
  location: string;
  ref?: string | null;
}

export interface KnowledgeBaseCatalog {
  config_status: ConfigStatus;
  config_file: string;
  errors: string[];
  knowledge_bases: KnowledgeBase[];
}

export interface RawImpactReference {
  page_path: string;
  source_id: string | null;
  previous_revision: string | null;
  current_revision: string | null;
  locator: string | null;
  raw_path: string | null;
  footnote_id: string | null;
  statement_excerpt: string | null;
  status: 'affected' | 'unaffected' | 'unknown';
  reason: string;
}

export interface RawImpactPage {
  path: string;
  title: string;
  classification: string;
  references: RawImpactReference[];
  status: 'affected' | 'unknown';
  affected_reference_count: number;
  unknown_reference_count: number;
}

export interface RawImpactSource {
  source_id: string;
  adapter: 'git' | 'filesystem';
  previous_revisions: string[];
  current_revision: string | null;
  status: 'changed' | 'changed_unreferenced' | 'unchanged' | 'unknown';
  changed_file_count: number | null;
  affected_reference_count: number;
  unknown_reference_count: number;
  message: string | null;
}

export interface RawRevisionImpact {
  knowledge_base_id: string;
  snapshot_id: string;
  release_sequence: number;
  checked_at: string;
  status: 'no_raw_dependencies' | 'up_to_date' | 'changes_detected' | 'impact_unknown' | 'no_linked_evidence_changed';
  summary: {
    source_count: number;
    changed_source_count: number;
    unknown_source_count: number;
    affected_page_count: number;
    unknown_page_count: number;
    unaffected_reference_count: number;
  };
  sources: RawImpactSource[];
  pages: RawImpactPage[];
  limitations: string[];
}



export interface WikiPageSummary {
  page_id: string;
  title: string;
  path: string;
}

export interface ReaderWarning {
  message: string;
}

export interface WikiSnapshot {
  knowledge_base_id: string;
  display_name: string;
  snapshot_id: string;
  visibility_manifest_id: string;
  release_sequence: number;
  page_count: number;
  hidden_page_count: number;
  warning_count: number;
  pages: WikiPageSummary[];
  warnings: ReaderWarning[];
}

export interface WikiPage extends WikiPageSummary {
  knowledge_base_id: string;
  snapshot_id: string;
  visibility_manifest_id: string;
  release_sequence: number;
  markdown: string;
}

export interface SearchResult {
  page_id: string;
  title: string;
  path: string;
  snippet: string;
  matched_fields: Array<'title' | 'body'>;
}

export interface SearchResponse {
  knowledge_base_id: string;
  snapshot_id: string;
  visibility_manifest_id: string;
  release_sequence: number;
  query: string;
  total: number;
  limit: number;
  offset: number;
  results: SearchResult[];
}

export type GraphDirection = 'outgoing' | 'incoming' | 'both';

export interface GraphNode {
  page_id: string;
  title: string;
  path: string;
}

export interface GraphEdge {
  source_page_id: string;
  target_page_id: string;
  link_text: string;
  target_path: string;
  anchor: string | null;
}

export interface GraphWarning {
  page_id: string | null;
  target: string | null;
  reason: string;
}

export type GraphTruncationReason = 'node_limit' | 'link_limit' | 'edge_limit' | 'warning_limit';

export interface GraphResponse {
  knowledge_base_id: string;
  snapshot_id: string;
  visibility_manifest_id: string;
  release_sequence: number;
  nodes: GraphNode[];
  edges: GraphEdge[];
  warnings: GraphWarning[];
  truncated: boolean;
  truncation_reasons: GraphTruncationReason[];
  total_pages: number;
  indexed_edge_count: number;
}

export interface GraphRequest {
  pageId?: string;
  direction?: GraphDirection;
  depth?: 1 | 2;
  limit?: number;
  snapshotId: string;
  visibilityManifestId?: string;
}
