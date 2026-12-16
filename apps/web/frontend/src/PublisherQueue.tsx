import { useEffect, useState } from 'react';
import { Check, History, RefreshCw } from 'lucide-react';
import {
  fetchPublishableCandidates,
  fetchReleaseHistory,
  publishReviewCandidate,
} from './api';
import type {
  PublishableCandidateSummary,
  ReleaseHead,
  ReleaseRecord,
} from './api';

type Pane = 'queue' | 'history';

function idempotencyKey(): string {
  const random = globalThis.crypto?.randomUUID?.()
    ?? (Date.now().toString(36) + Math.random().toString(36));
  return 'publish-' + random.replace(/[^A-Za-z0-9]/g, '').slice(0, 48);
}

function shortId(value: string | null | undefined, size = 20): string {
  if (!value) return '—';
  return value.length > size ? value.slice(0, size) + '…' : value;
}

function formatDate(value: string | null | undefined): string {
  if (!value) return '—';
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
}

function operationLabel(operation: string): string {
  return ({ ingest: '首次整理', update: '增量更新', import: '外部导入' } as Record<string, string>)[operation] ?? operation;
}

function actionLabel(action: string): string {
  return ({ initial_import: '首次导入', publish: '发布', rollback: '回滚' } as Record<string, string>)[action] ?? action;
}

export default function PublisherQueue({ knowledgeBaseId }: { knowledgeBaseId: string }) {
  const [pane, setPane] = useState<Pane>('queue');
  const [candidates, setCandidates] = useState<PublishableCandidateSummary[]>([]);
  const [releases, setReleases] = useState<ReleaseRecord[]>([]);
  const [head, setHead] = useState<ReleaseHead | null>(null);
  const [reasons, setReasons] = useState<Record<string, string>>({});
  const [pendingId, setPendingId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  async function refresh(signal?: AbortSignal) {
    setLoading(true);
    setError(null);
    try {
      const [nextCandidates, history] = await Promise.all([
        fetchPublishableCandidates(knowledgeBaseId, signal),
        fetchReleaseHistory(knowledgeBaseId, signal),
      ]);
      if (signal?.aborted) return;
      setCandidates(nextCandidates);
      setReleases(history.releases);
      setHead(history.head);
    } catch (loadError) {
      if (loadError instanceof DOMException && loadError.name === 'AbortError') return;
      if (!signal?.aborted) {
        setError(loadError instanceof Error ? loadError.message : '无法加载发布队列');
      }
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }

  useEffect(() => {
    const controller = new AbortController();
    void refresh(controller.signal);
    return () => controller.abort();
  }, [knowledgeBaseId]);

  async function publish(candidate: PublishableCandidateSummary) {
    const reason = (reasons[candidate.candidate_id] ?? '').trim();
    if (!reason) {
      setActionError('发布前必须填写发布理由。');
      return;
    }
    setPendingId(candidate.candidate_id);
    setActionError(null);
    setNotice(null);
    try {
      const result = await publishReviewCandidate(candidate.candidate_id, {
        contract_version: '1',
        idempotency_key: idempotencyKey(),
        approval_id: candidate.approval_id,
        expected_current_snapshot_id: candidate.base_snapshot_id,
        expected_current_release_sequence: candidate.base_release_sequence,
        reason,
      });
      setNotice('发布成功，Release #' + result.release.sequence + '。');
      setReasons(current => {
        const next = { ...current };
        delete next[candidate.candidate_id];
        return next;
      });
      await refresh();
      setPane('history');
    } catch (actionFailure) {
      setActionError(actionFailure instanceof Error ? actionFailure.message : '发布失败');
    } finally {
      setPendingId(null);
    }
  }

  return (
    <main className="workspace-content review-center" aria-labelledby="publisher-queue-title">
      <header className="workspace-panel-heading review-center-heading">
        <div>
          <h1 id="publisher-queue-title">知识发布队列</h1>
          <p>仅展示已批准且仍基于当前正式版本的候选摘要。此视图不开放 Candidate Diff、Evidence 或 Raw 内容。</p>
        </div>
        <button className="icon-button" type="button" onClick={() => void refresh()} disabled={loading}
          title="刷新发布队列" aria-label="刷新发布队列">
          <RefreshCw size={16} className={loading ? 'spin' : ''} />
        </button>
      </header>

      <div className="review-center-tabs" role="tablist" aria-label="发布工作区视图">
        <button type="button" role="tab" aria-selected={pane === 'queue'} onClick={() => setPane('queue')}>
          <Check size={16} aria-hidden="true" /> 待发布候选 <span>{candidates.length}</span>
        </button>
        <button type="button" role="tab" aria-selected={pane === 'history'} onClick={() => setPane('history')}>
          <History size={16} aria-hidden="true" /> 发布历史 <span>{releases.length}</span>
        </button>
      </div>

      {error && <p className="workspace-notice" role="alert">{error}</p>}
      {notice && <p className="review-notice" role="status"><Check size={16} />{notice}</p>}
      {actionError && <p className="workspace-notice" role="alert">{actionError}</p>}

      {pane === 'history' ? (
        <section className="review-history" aria-labelledby="publisher-history-title">
          <div className="review-section-heading">
            <div>
              <h2 id="publisher-history-title">发布记录</h2>
              <p>发布和回滚均作为追加式 Release 事件保留。</p>
            </div>
            {head && <span className="review-head-pill">当前版本 · #{head.release_sequence}</span>}
          </div>
          {loading ? <p className="workspace-notice" role="status">正在加载发布历史…</p> : releases.length ? (
            <ol className="review-release-list">
              {releases.map(release => (
                <li key={release.release_id} className="review-release-item">
                  <span className="review-release-sequence">#{release.sequence}</span>
                  <div className="review-release-content">
                    <div className="review-release-title">
                      <strong>{actionLabel(release.action)}</strong>
                      <time dateTime={release.created_at}>{formatDate(release.created_at)}</time>
                    </div>
                    <p>{release.reason}</p>
                    <dl className="review-release-meta">
                      <div><dt>发布人</dt><dd>{shortId(release.actor_principal_id, 18)}</dd></div>
                      <div><dt>Snapshot</dt><dd><code>{shortId(release.to_snapshot_id, 24)}</code></dd></div>
                      {release.approval_id && <div><dt>Approval</dt><dd><code>{shortId(release.approval_id, 20)}</code></dd></div>}
                      {release.candidate_id && <div><dt>Candidate</dt><dd><code>{shortId(release.candidate_id, 20)}</code></dd></div>}
                    </dl>
                  </div>
                </li>
              ))}
            </ol>
          ) : <p className="review-empty">暂无发布记录。</p>}
        </section>
      ) : (
        <section className="review-history" aria-labelledby="publisher-queue-heading">
          <div className="review-section-heading">
            <div>
              <h2 id="publisher-queue-heading">已批准 · 待发布</h2>
              <p>只有基线仍等于当前正式 Head 的候选才会出现在队列中。</p>
            </div>
            {head && <span className="review-head-pill">当前正式版本 · #{head.release_sequence}</span>}
          </div>
          {loading ? <p className="review-empty" role="status">正在加载发布队列…</p> : candidates.length ? (
            <div className="publisher-queue-list">
              {candidates.map(candidate => (
                <article key={candidate.candidate_id} className="review-decision-form review-publish-form">
                  <div className="review-section-heading">
                    <div>
                      <h3>{operationLabel(candidate.operation)} Candidate</h3>
                      <p><code>{candidate.candidate_id}</code></p>
                    </div>
                    <span className="review-status is-pass">已批准</span>
                  </div>
                  <dl className="review-release-meta">
                    <div><dt>基线 Release</dt><dd>#{candidate.base_release_sequence}</dd></div>
                    <div><dt>批准时间</dt><dd>{formatDate(candidate.approved_at)}</dd></div>
                    <div><dt>候选创建</dt><dd>{formatDate(candidate.created_at)}</dd></div>
                  </dl>
                  <label className="review-reason-label">
                    发布理由
                    <textarea rows={2} value={reasons[candidate.candidate_id] ?? ''}
                      onChange={event => setReasons(current => ({
                        ...current, [candidate.candidate_id]: event.target.value,
                      }))}
                      placeholder="说明本次发布的原因。" />
                  </label>
                  <button type="button" className="review-action-button is-approve"
                    disabled={pendingId !== null || !(reasons[candidate.candidate_id] ?? '').trim()}
                    onClick={() => void publish(candidate)}>
                    <Check size={16} />
                    {pendingId === candidate.candidate_id ? '发布中…' : '发布到正式 Wiki'}
                  </button>
                </article>
              ))}
            </div>
          ) : <p className="review-empty">当前没有基于最新正式版本且已批准的待发布候选。</p>}
        </section>
      )}
    </main>
  );
}
