import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import {
  Alert,
  Button,
  Collapse,
  Empty,
  Image,
  Input,
  Modal,
  Segmented,
  Space,
  Spin,
  Tabs,
  Tag,
  Typography,
  theme,
} from 'antd';
import {
  CheckCircleFilled,
  ClockCircleOutlined,
  CloseCircleFilled,
  ExclamationCircleFilled,
  PlayCircleOutlined,
  SearchOutlined,
} from '@ant-design/icons';
import XMarkdown from '@ant-design/x-markdown';
import { apiUrl } from '../../api/client';
import { getRunReportMarkdown, getRunReportStructured } from '../../api/runs';
import type {
  ReportCase,
  ReportExecution,
  ReportKeyframe,
  ReportProject,
  ReportStep,
  ReportStructured,
  ReportTask,
} from '../../api/runs';
import { fmtDuration, fmtTokens } from '../../lib/format';
import { t } from '../../i18n';
import AiFixModal from '../AiFixModal';
import KeyframePlayer from './KeyframePlayer';

const NODE_LABELS: Record<string, string> = {
  aiAct: '操作',
  aiAssert: '断言',
  aiWaitFor: '等待条件',
  aiQuery: '查询',
  aiInput: '输入',
  aiTap: '点击',
  gotoUrl: '打开页面',
  sleep: '等待',
  upload: '上传文件',
  download: '下载文件',
  dbAssert: '数据库比对',
  'runner:host-result': '执行异常',
  execution: '执行段',
};

const NODE_COLORS: Record<string, string> = {
  aiAct: 'purple',
  aiAssert: 'green',
  aiWaitFor: 'orange',
  aiQuery: 'cyan',
  gotoUrl: 'blue',
  upload: 'blue',
  download: 'green',
  dbAssert: 'purple',
  'runner:host-result': 'red',
  execution: 'blue',
};

function StatusDot({ status }: { status: string }) {
  if (status === 'failed') return <CloseCircleFilled style={{ color: '#ff4d4f' }} />;
  if (status === 'warning') return <ExclamationCircleFilled style={{ color: '#faad14' }} />;
  if (status === 'passed' || status === 'success' || status === 'succeeded') {
    return <CheckCircleFilled style={{ color: '#52c41a' }} />;
  }
  return <ClockCircleOutlined style={{ color: '#8c8c8c' }} />;
}

function statusText(status: string): string {
  if (status === 'passed' || status === 'success' || status === 'succeeded') return t('通过');
  if (status === 'failed') return t('失败');
  if (status === 'warning') return t('需留意');
  if (status === 'not-run') return t('未执行');
  return status;
}

function rawText(value: unknown): string {
  if (value === null || value === undefined || value === '') return '';
  if (typeof value === 'string') return value;
  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return String(value);
  }
}

function stepMatches(step: ReportStep, q: string): boolean {
  return [step.title, step.summary, step.thought, step.error, step.notRunReason]
    .filter(Boolean)
    .some((value) => String(value).toLowerCase().includes(q));
}

/** 单份执行的报告：结构化可用就用 v2，否则退回 Markdown。 */
export function RunReportView({ runId, available = true }: { runId: string; available?: boolean }) {
  const structured = useQuery({
    queryKey: ['run-report', runId],
    queryFn: () => getRunReportStructured(runId),
    enabled: available,
    retry: false,
    staleTime: 60_000,
    // 报告转录在 run 收尾后才跑（大报告要 1~2 分钟），这期间接口返回 available=false。
    // 不轮询的话，用户正好在这个窗口打开页面就会一直停在「报告不可用」。
    refetchInterval: (query) =>
      query.state.data && !query.state.data.available && query.state.dataUpdateCount < 24
        ? 5000
        : false,
  });

  if (!available) return <Empty description={t('本次执行没有可用报告')} />;
  if (structured.isLoading) {
    return (
      <div style={{ textAlign: 'center', padding: 48 }}>
        <Spin />
      </div>
    );
  }
  if (structured.isError || !structured.data) {
    return <Alert type="info" showIcon message={t('报告不可用（可能已被清理）')} />;
  }
  if (structured.data.available && structured.data.data) {
    return (
      <ReportView
        data={structured.data.data}
        assetBase={apiUrl(`/reports/${runId}/markdown/`)}
        title={t('执行报告')}
      />
    );
  }
  return <MarkdownReport runId={runId} />;
}

/** 任务级聚合报告：批次下所有 run 的报告合并后的视图。 */
export default function ReportView({
  data,
  assetBase,
  title,
}: {
  data: ReportStructured;
  assetBase: string;
  title: string;
}) {
  const [tab, setTab] = useState<'keyframes' | 'details'>('keyframes');
  const [query, setQuery] = useState('');
  // 详情 tab 默认展开；「紧凑」把每个用例折叠成一行，方便扫失败项
  const [mode, setMode] = useState<'compact' | 'detailed'>('detailed');
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());
  const q = query.trim().toLowerCase();

  const groups = data.projects
    .map((project) => {
      const projectHit = !q || project.name.toLowerCase().includes(q) || project.projectName.toLowerCase().includes(q);
      const cases = project.cases
        .map((item) => {
          const caseHit = !q || projectHit || item.name.toLowerCase().includes(q);
          const steps = q && !caseHit ? item.steps.filter((step) => stepMatches(step, q)) : item.steps;
          return { item, steps, hit: !q || caseHit || steps.length > 0 };
        })
        .filter((entry) => entry.hit);
      return { project, cases, hit: !q || projectHit || cases.length > 0 };
    })
    .filter((group) => group.hit);

  const toggle = (key: string) =>
    setCollapsed((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });

  const changeMode = (value: string | number) => {
    const next = value === 'compact' ? 'compact' : 'detailed';
    setMode(next);
    setCollapsed(
      next === 'compact'
        ? new Set(data.projects.flatMap((project) => project.cases.map((item) => caseKey(project, item))))
        : new Set(),
    );
  };

  const isOpen = (key: string) => (q ? true : !collapsed.has(key));
  const showProjectHead = data.projects.length > 1 || data.kind === 'batch';

  return (
    <div className="qa-report">
      <ReportHeader data={data} title={title} />

      {data.legacy && (
        <Alert
          type="info"
          showIcon
          style={{ marginBottom: 16 }}
          message={t('这份报告没有用例结构，已按执行段展示')}
        />
      )}

      <Tabs
        activeKey={tab}
        onChange={(key) => setTab(key as 'keyframes' | 'details')}
        items={[
          { key: 'keyframes', label: t('关键帧播放') },
          { key: 'details', label: t('AI 执行细节') },
        ]}
      />

      {tab === 'keyframes' ? (
        <KeyframeTab data={data} assetBase={assetBase} onShowDetails={() => setTab('details')} />
      ) : (
        <>
          <Space wrap style={{ marginBottom: 16 }}>
            <Input
              allowClear
              prefix={<SearchOutlined />}
              placeholder={t('搜索用例、步骤、断言、报错…')}
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              style={{ width: 320 }}
            />
            <Segmented
              value={mode}
              onChange={changeMode}
              options={[
                { label: t('紧凑'), value: 'compact' },
                { label: t('详细'), value: 'detailed' },
              ]}
            />
            {data.sources.length > 1 && (
              <Tag color="blue">{t('已聚合 {n} 份执行报告', { n: data.sources.length })}</Tag>
            )}
          </Space>

          {groups.length === 0 ? (
            <Empty description={q ? t('没有匹配「{query}」的步骤', { query }) : t('报告里没有用例结果')} />
          ) : (
            <div className="qa-report-projects">
              {groups.map(({ project, cases }) => (
                <section className="qa-report-project" key={project.id}>
                  {showProjectHead && (
                    <div className="qa-report-project-head">
                      <StatusDot status={project.status} />
                      <span className="qa-report-project-name">
                        {project.projectName || project.name}
                      </span>
                      {project.shardCount !== null && project.shardCount > 1 && (
                        <Tag>{t('分片 {index}/{total}', { index: project.shardIndex ?? 0, total: project.shardCount })}</Tag>
                      )}
                      <span className="qa-report-project-meta">
                        <span>{t('{n} 个用例', { n: project.cases.length })}</span>
                        {cases.length !== project.cases.length && <span>{t('{n} 匹配', { n: cases.length })}</span>}
                      </span>
                    </div>
                  )}
                  <div className="qa-report-cases">
                    {cases.map(({ item, steps }) => {
                      const key = caseKey(project, item);
                      const open = isOpen(key);
                      return (
                        <CaseCard
                          key={key}
                          item={item}
                          steps={steps}
                          open={open}
                          assetBase={assetBase}
                          onToggle={() => toggle(key)}
                        />
                      );
                    })}
                  </div>
                </section>
              ))}
            </div>
          )}
        </>
      )}
    </div>
  );
}

/** 报告的主视图：默认打开关键帧回放，直接以 4x 播放第一个有截图的用例。 */
function KeyframeTab({
  data,
  assetBase,
  onShowDetails,
}: {
  data: ReportStructured;
  assetBase: string;
  onShowDetails: () => void;
}) {
  const { token } = theme.useToken();
  const cases = useMemo(
    () =>
      data.projects
        .flatMap((project) =>
          project.cases.map((item) => ({
            key: `${project.id}:${item.id}`,
            project,
            item,
            frames: caseKeyframes(item),
          })),
        )
        .filter((entry) => entry.frames.length > 0),
    [data],
  );
  const [selectedKey, setSelectedKey] = useState<string | null>(null);
  // 默认先看失败的用例——通过的关键帧通常只在需要复盘时才翻
  const selected =
    cases.find((entry) => entry.key === selectedKey) ??
    cases.find((entry) => entry.item.status === 'failed') ??
    cases[0] ??
    null;

  if (!selected) {
    return (
      <Empty description={t('这份报告没有可回放的关键帧')}>
        <Button type="primary" onClick={onShowDetails}>
          {t('查看 AI 执行细节')}
        </Button>
      </Empty>
    );
  }

  return (
    <div style={{ display: 'flex', gap: 16, alignItems: 'flex-start' }}>
      {cases.length > 1 && (
        <div
          style={{
            width: 280,
            maxHeight: 560,
            overflowY: 'auto',
            display: 'flex',
            flexDirection: 'column',
            gap: 6,
          }}
        >
          {cases.map((entry) => {
            const active = entry.key === selected.key;
            return (
              <button
                key={entry.key}
                type="button"
                onClick={() => setSelectedKey(entry.key)}
                aria-pressed={active}
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: 8,
                  width: '100%',
                  padding: '8px 10px',
                  borderRadius: 8,
                  cursor: 'pointer',
                  textAlign: 'left',
                  border: `1px solid ${active ? token.colorPrimary : token.colorBorderSecondary}`,
                  background: active ? token.colorPrimaryBg : token.colorBgContainer,
                  color: token.colorText,
                }}
              >
                <StatusDot status={entry.item.status} />
                <span
                  style={{
                    flex: 1,
                    minWidth: 0,
                    overflow: 'hidden',
                    textOverflow: 'ellipsis',
                    whiteSpace: 'nowrap',
                  }}
                >
                  {entry.item.name}
                </span>
                <Tag bordered={false} style={{ marginInlineEnd: 0 }}>
                  {t('{n} 帧', { n: entry.frames.length })}
                </Tag>
              </button>
            );
          })}
        </div>
      )}

      <div style={{ flex: 1, minWidth: 0 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 8 }}>
          <StatusDot status={selected.item.status} />
          <Typography.Text strong>{selected.item.name}</Typography.Text>
          {selected.project.projectName && (
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              {selected.project.projectName}
            </Typography.Text>
          )}
          <Tag>{t('{n} 张关键帧', { n: selected.frames.length })}</Tag>
        </div>
        <KeyframePlayer
          key={selected.key}
          frames={selected.frames}
          assetBase={assetBase}
          autoPlay
          initialSpeed={4}
        />
      </div>
    </div>
  );
}

function ReportHeader({ data, title }: { data: ReportStructured; title: string }) {
  const allPassed = data.stats.failed === 0 && data.stats.cases > 0;
  return (
    <div className="qa-report-header">
      <div>
        <Typography.Title level={4} style={{ margin: 0 }}>
          {title}
        </Typography.Title>
        <Space size={8} wrap style={{ marginTop: 8 }}>
          <Tag color={allPassed ? 'success' : data.stats.failed ? 'error' : 'default'}>
            {t('{passed}/{total} 用例通过', { passed: data.stats.passed, total: data.stats.cases })}
          </Tag>
          {data.stats.failed > 0 && <Tag color="error">{t('{n} 个失败', { n: data.stats.failed })}</Tag>}
          <Tag>{t('耗时 {duration}', { duration: fmtDuration(data.stats.durationMs) })}</Tag>
          <Tag>{t('{n} 个步骤', { n: data.stats.steps })}</Tag>
          {data.stats.keyframes > 0 && (
            <Tag>{t('{n} 张关键帧', { n: data.stats.keyframes })}</Tag>
          )}
          <Tag>{fmtTokens(data.stats.tokens.total)} tokens</Tag>
          {data.stats.models.length > 0 && <Tag>{data.stats.models.map((m) => m.model).join(' / ')}</Tag>}
        </Space>
      </div>
    </div>
  );
}

function caseKey(project: ReportProject, item: ReportCase): string {
  return `${project.id}:${item.id}`;
}

type CaseFrame = ReportKeyframe & { stepTitle: string };

function caseKeyframes(item: ReportCase): CaseFrame[] {
  return item.steps
    .flatMap((step) => step.keyframes.map((frame) => ({ ...frame, stepTitle: step.title })))
    .sort((left, right) => (left.time ?? 0) - (right.time ?? 0));
}

function CaseCard({
  item,
  steps,
  open,
  assetBase,
  onToggle,
}: {
  item: ReportCase;
  steps: ReportStep[];
  open: boolean;
  assetBase: string;
  onToggle: () => void;
}) {
  const [replay, setReplay] = useState<ReportKeyframe[] | null>(null);
  const [fixOpen, setFixOpen] = useState(false);
  const frames = useMemo(() => caseKeyframes(item), [item]);
  return (
    <article className="qa-report-case">
      <div
        className={`qa-report-case-head${open ? ' is-open' : ''}`}
        role="button"
        tabIndex={0}
        onClick={onToggle}
        onKeyDown={(event) => {
          if (event.key === 'Enter' || event.key === ' ') onToggle();
        }}
      >
        <span className="qa-report-caret">{open ? '▾' : '▸'}</span>
        <StatusDot status={item.status} />
        <span className="qa-report-case-name">{item.name}</span>
        <span className="qa-report-case-meta">
          <Tag bordered={false}>{t('{n} 步', { n: item.steps.length })}</Tag>
          {steps.length !== item.steps.length && <Tag color="blue">{t('{n} 匹配', { n: steps.length })}</Tag>}
          <Tag bordered={false} icon={<ClockCircleOutlined />}>
            {fmtDuration(item.durationMs)}
          </Tag>
          {item.attemptCount > 1 && <Tag color="warning">{t('{n} 次尝试', { n: item.attemptCount })}</Tag>}
          {item.status !== 'passed' && <Tag color={item.status === 'failed' ? 'error' : 'default'}>{statusText(item.status)}</Tag>}
          {item.caseUuid && (
            <Link to={`/cases/${item.caseUuid}`} onClick={(event) => event.stopPropagation()}>
              {t('用例')}
            </Link>
          )}
          {item.caseUuid && item.status === 'failed' && (
            <Button
              type="text"
              size="small"
              onClick={(event) => {
                event.stopPropagation();
                setFixOpen(true);
              }}
              onKeyDown={(event) => event.stopPropagation()}
            >
              {t('AI 修复')}
            </Button>
          )}
          {frames.length > 1 && (
            <Button
              type="text"
              size="small"
              icon={<PlayCircleOutlined />}
              title={t('关键帧回放')}
              onClick={(event) => {
                event.stopPropagation();
                setReplay(frames);
              }}
              onKeyDown={(event) => event.stopPropagation()}
            >
              {t('关键帧')}
            </Button>
          )}
        </span>
      </div>
      {open && (
        <>
          <CaseTimeline frames={frames} assetBase={assetBase} onReplay={setReplay} />
          <div className="qa-report-steps">
            {steps.length === 0 ? (
              <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={t('没有匹配的步骤')} />
            ) : (
              steps.map((step) => <StepCard key={step.id} step={step} assetBase={assetBase} />)
            )}
          </div>
        </>
      )}

      <Modal
        open={replay !== null}
        onCancel={() => setReplay(null)}
        footer={null}
        width={1000}
        title={t('{name} · 关键帧回放', { name: item.name })}
        destroyOnHidden
      >
        {replay && <KeyframePlayer frames={replay} assetBase={assetBase} />}
      </Modal>
      <AiFixModal
        open={fixOpen}
        caseId={item.caseUuid ?? ''}
        caseName={item.name}
        onClose={() => setFixOpen(false)}
      />
    </article>
  );
}

/** 用例级关键帧时间线：把各步骤的截图按时间串起来，对应原版报告顶部的胶片条。 */
function CaseTimeline({
  frames,
  assetBase,
  onReplay,
}: {
  frames: CaseFrame[];
  assetBase: string;
  onReplay: (frames: ReportKeyframe[]) => void;
}) {
  if (frames.length === 0) return null;
  const first = frames[0]?.time ?? 0;
  return (
    <div className="qa-case-timeline">
      <div className="qa-case-timeline-head">
        <span>{t('关键帧时间线')}</span>
        {frames.length > 1 && (
          <Button size="small" type="text" icon={<PlayCircleOutlined />} onClick={() => onReplay(frames)}>
            {t('回放整个用例')}
          </Button>
        )}
      </div>
      <div className="qa-case-strip">
        {frames.map((frame, index) => (
          <figure className="qa-case-frame" key={`${frame.id}-${index}`} title={`${frame.stepTitle} · ${frame.label}`}>
            <Image
              src={`${assetBase}${frame.url}`}
              alt={frame.label}
              width={120}
              height={68}
              style={{ objectFit: 'cover', borderRadius: 6 }}
              preview={{ mask: t('查看') }}
            />
            <figcaption>{clock((frame.time ?? first) - first)}</figcaption>
          </figure>
        ))}
      </div>
    </div>
  );
}

function clock(ms: number): string {
  const total = Math.max(0, Math.round(ms / 1000));
  return `${String(Math.floor(total / 60)).padStart(2, '0')}:${String(total % 60).padStart(2, '0')}`;
}

function StepCard({ step, assetBase }: { step: ReportStep; assetBase: string }) {
  const taskCount = step.executions.reduce((total, execution) => total + execution.tasks.length, 0);
  return (
    <section className={`qa-report-step status-${step.status}`}>
      {!step.synthetic && (
        <div className="qa-report-step-head">
          {(NODE_LABELS[step.node] ?? step.node) !== step.title && (
            <Tag color={NODE_COLORS[step.node] ?? 'default'}>{t(NODE_LABELS[step.node] ?? step.node)}</Tag>
          )}
          <span className="qa-report-step-title">{step.title}</span>
          <span className="qa-report-step-meta">
            {step.durationMs !== null && <span>{fmtDuration(step.durationMs)}</span>}
            {step.metrics?.totalTokens ? <span>{fmtTokens(Number(step.metrics.totalTokens))} tokens</span> : null}
          </span>
        </div>
      )}

      {step.summary && <div className="qa-report-step-summary">{step.summary}</div>}
      {step.thought && <div className="qa-report-thought">{step.thought}</div>}
      {step.error && <Alert type="error" showIcon message={step.error} style={{ margin: '8px 0' }} />}
      {step.notRunReason && <Alert type="warning" showIcon message={step.notRunReason} style={{ margin: '8px 0' }} />}

      {step.keyframes.length > 0 && (
        <KeyframePlayer key={step.id} frames={step.keyframes} assetBase={assetBase} />
      )}

      {step.executions.length > 0 && (
        <Collapse
          ghost
          size="small"
          className="qa-report-exec-detail"
          items={[
            {
              key: 'detail',
              label: t('执行明细（{n} 个步骤事件）', { n: taskCount }),
              children: step.executions.map((execution, index) => (
                <ExecutionBlock key={`${execution.id}-${index}`} execution={execution} />
              )),
            },
          ]}
        />
      )}
    </section>
  );
}

function ExecutionBlock({ execution }: { execution: ReportExecution }) {
  return (
    <div className="qa-report-execution">
      <div className="qa-report-execution-head">
        <StatusDot status={execution.status} />
        <span className="qa-report-execution-name">{execution.name}</span>
        <span className="qa-report-execution-meta">{fmtDuration(execution.durationMs)}</span>
      </div>
      <div className="qa-report-tasks">
        {execution.tasks.map((task) => (
          <TaskRow key={task.index} task={task} />
        ))}
      </div>
    </div>
  );
}

function TaskRow({ task }: { task: ReportTask }) {
  const rawSections = [
    { key: 'param', label: t('参数'), value: task.param },
    { key: 'output', label: t('输出'), value: task.output },
    { key: 'log', label: t('日志'), value: task.log },
    { key: 'reasoning', label: t('推理过程'), value: task.reasoning },
    { key: 'usage', label: t('模型用量'), value: task.usage },
  ].filter((section) => section.value !== null && section.value !== undefined && section.value !== '');

  return (
    <div className={`qa-report-task status-${task.status}`}>
      <div className="qa-report-rail">
        <StatusDot status={task.status} />
      </div>
      <div className="qa-report-task-body">
        <div className="qa-report-task-head">
          <Tag className="qa-report-kind">{task.title}</Tag>
          <span className="qa-report-task-detail">{task.detail || '—'}</span>
          <span className="qa-report-task-meta">
            {task.durationMs !== null && <span className="qa-report-duration">{fmtDuration(task.durationMs)}</span>}
          </span>
        </div>
        {task.error && <Alert type="error" showIcon message={task.error} style={{ margin: '8px 0' }} />}
        {task.thought && <div className="qa-report-thought">{task.thought}</div>}
        {rawSections.length > 0 && (
          <Collapse
            ghost
            size="small"
            className="qa-report-raw"
            items={rawSections.map((section) => ({
              key: section.key,
              label: section.label,
              children: <pre className="qa-report-json">{rawText(section.value)}</pre>,
            }))}
          />
        )}
      </div>
    </div>
  );
}

function MarkdownReport({ runId }: { runId: string }) {
  const { data, isLoading, isError } = useQuery({
    queryKey: ['run-report-md', runId],
    queryFn: () => getRunReportMarkdown(runId),
    retry: false,
    staleTime: 60_000,
    refetchInterval: (query) =>
      query.state.data && !query.state.data.available && query.state.dataUpdateCount < 24
        ? 5000
        : false,
  });

  if (isLoading) {
    return (
      <div style={{ textAlign: 'center', padding: 48 }}>
        <Spin />
      </div>
    );
  }
  if (isError || !data || !data.available) {
    return <Alert type="info" showIcon message={t('报告不可用（可能已被清理）')} />;
  }
  return (
    <div className="qa-report-md">
      <XMarkdown content={data.markdown} />
    </div>
  );
}
