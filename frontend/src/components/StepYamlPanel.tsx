import { useEffect, useMemo, useRef, useState } from 'react';
import {
  Button,
  Input,
  InputNumber,
  Select,
  Space,
  Switch,
  Tag,
  Tooltip,
  theme,
} from 'antd';
import {
  CheckCircleOutlined,
  CloseCircleOutlined,
  DeleteOutlined,
  PlayCircleOutlined,
} from '@ant-design/icons';
import type { ProjectDataSource, RunDetail } from '../api/types';
import { t } from '../i18n';
import { stepKindLabel, yamlRows, type Step, type StepOption } from '../lib/caseYaml';
import { useResizablePercent } from '../lib/useResizablePercent';
import DbAssertFields from './DbAssertFields';
import CaptureFields from './CaptureFields';

const STEP_COLORS = [
  '#7dd3fc',
  '#c4b5fd',
  '#fbbf24',
  '#6ee7b7',
  '#fda4af',
  '#67e8f9',
  '#fdba74',
  '#bef264',
];

/** YAML 行高（与 global.css 的 .qa-yaml-line 保持一致），块高度按行数算。 */
const LINE_HEIGHT = 20;

interface Props {
  yaml: string;
  steps: Step[];
  options: Record<string, StepOption>;
  onOptionChange: (key: string, option: StepOption) => void;
  trial?: RunDetail | null;
  trialBusy?: boolean;
  onTrial?: (caseIndex: number, stepLimit: number) => void;
  /** 目录跳转后高亮的 key（case-{i} / step-{i}-{j}） */
  highlightKey?: string;
  onSelectStep?: (key: string) => void;
  datasources?: ProjectDataSource[];
  /** YAML 校验结果：面板边框和标题颜色跟着它变 */
  validation?: { ok: boolean; case_count: number; errors: string[] } | null;
  onClearYaml?: () => void;
}

/** 步骤气泡 + 独立 YAML 视图，块按行数等高，中间可拖拽调宽。 */
export default function StepYamlPanel({
  yaml,
  steps,
  options,
  onOptionChange,
  trial,
  trialBusy = false,
  onTrial,
  highlightKey,
  onSelectStep,
  datasources = [],
  validation,
  onClearYaml,
}: Props) {
  const { token } = theme.useToken();
  const stepSplit = useResizablePercent('qa-split-step-yaml', 52, 28, 72);

  const rows = useMemo(() => yamlRows(yaml, steps), [yaml, steps]);
  const results = useMemo(
    () =>
      new Map(
        (trial?.step_results ?? []).map((item) => [
          `${item.case_index}:${item.step}`,
          item,
        ]),
      ),
    [trial],
  );
  const caseCount = useMemo(
    () => new Set(steps.map((step) => step.case_index)).size,
    [steps],
  );

  // 左气泡和右 YAML 用同一份分块：每块高度至少是它包含的 YAML 行数 × 行高
  const blocks = useMemo(
    () =>
      rows.map((row) => {
        const stepKey = row.step
          ? `step-${row.step.case_index}-${row.step.index}`
          : null;
        const key = stepKey ?? `row-${row.lines[0]?.no ?? 0}`;
        return {
          key,
          row,
          stepKey,
          minHeight: Math.max(LINE_HEIGHT, row.lines.length * LINE_HEIGHT),
        };
      }),
    [rows],
  );

  const activeStepKey = highlightKey?.startsWith('step-') ? highlightKey : null;
  const activeCaseKey = highlightKey?.startsWith('case-') ? highlightKey : null;
  const activeLineNos = useMemo(() => {
    const nos = new Set<number>();
    for (const row of rows) {
      if (!row.step) continue;
      const key = `step-${row.step.case_index}-${row.step.index}`;
      if (key === activeStepKey || activeCaseKey === `case-${row.step.case_index}`) {
        row.lines.forEach((line) => nos.add(line.no));
      }
    }
    return nos;
  }, [rows, activeStepKey, activeCaseKey]);

  const bubblesRef = useRef<HTMLDivElement>(null);
  const yamlBodyRef = useRef<HTMLDivElement>(null);
  const panelRef = useRef<HTMLDivElement | null>(null) as {
    current: HTMLDivElement | null;
  };
  const linksRef = useRef<SVGGElement>(null);
  const linkFrame = useRef<number | null>(null);
  // 只跟随「用户最后操作的那一栏」，避免程序滚动触发的 scroll 事件反过来拉扯
  const activeSide = useRef<'bubbles' | 'yaml'>('bubbles');

  // 气泡内容可能比 YAML 行块更高：量出实际高度，把右侧对应块撑到同高
  const [blockHeights, setBlockHeights] = useState<Record<string, number>>({});
  useEffect(() => {
    const box = bubblesRef.current;
    if (!box) return;
    const measure = () => {
      const next: Record<string, number> = {};
      box.querySelectorAll<HTMLElement>('[data-block-key]').forEach((node) => {
        const key = node.dataset.blockKey;
        if (key) next[key] = node.offsetHeight;
      });
      setBlockHeights((prev) => {
        const nextKeys = Object.keys(next);
        const same =
          nextKeys.length === Object.keys(prev).length &&
          nextKeys.every((key) => prev[key] === next[key]);
        return same ? prev : next;
      });
      updateLinks();
    };
    measure();
    const observer = new ResizeObserver(measure);
    box
      .querySelectorAll<HTMLElement>('[data-block-key]')
      .forEach((node) => observer.observe(node));
    return () => observer.disconnect();
  }, [blocks]);

  useEffect(() => {
    updateLinks();
    window.addEventListener('resize', updateLinks);
    return () => window.removeEventListener('resize', updateLinks);
  }, [blocks]);

  /** 气泡右侧到对应 YAML 块的连接曲线，随滚动重画。 */
  const updateLinks = () => {
    if (linkFrame.current) cancelAnimationFrame(linkFrame.current);
    linkFrame.current = requestAnimationFrame(() => {
      linkFrame.current = null;
      const panel = panelRef.current;
      const box = bubblesRef.current;
      const body = yamlBodyRef.current;
      const group = linksRef.current;
      const svg = group?.ownerSVGElement;
      if (!panel || !box || !body || !group || !svg) return;
      const panelRect = panel.getBoundingClientRect();
      svg.setAttribute('viewBox', `0 0 ${panelRect.width} ${panelRect.height}`);
      group.replaceChildren();
      // 只连真正的步骤气泡；前置配置、用例标题块不画线
      box.querySelectorAll<HTMLElement>('[data-block-key^="step-"]').forEach((bubble) => {
        const key = bubble.dataset.blockKey;
        const target = key
          ? body.querySelector<HTMLElement>(`[data-yaml-key="${key}"]`)
          : null;
        if (!key || !target) return;
        const b = bubble.getBoundingClientRect();
        const firstLine = target.querySelector<HTMLElement>('.qa-yaml-line');
        if (b.bottom < panelRect.top || b.top > panelRect.bottom) return;
        const clampY = (value: number) =>
          Math.min(Math.max(value, panelRect.top), panelRect.bottom) - panelRect.top;
        const x1 = b.right - panelRect.left;
        const y1 = clampY(b.top + b.height / 2);
        // 终点精确落在该步骤第一行的 `-` 字符上（跳过行首缩进空格）
        const textEl = firstLine?.querySelector<HTMLElement>('.qa-yaml-text');
        const node = textEl?.firstChild;
        let x2: number;
        let y2: number;
        if (textEl && node && node.nodeType === Node.TEXT_NODE) {
          const raw = node.textContent ?? '';
          const indent = raw.length - raw.trimStart().length;
          const range = document.createRange();
          range.setStart(node, indent);
          range.setEnd(node, Math.min(indent + 1, raw.length));
          const charRect = range.getBoundingClientRect();
          x2 = charRect.left - panelRect.left;
          y2 = clampY(charRect.top + charRect.height / 2);
        } else {
          const lineRect = (textEl ?? firstLine ?? target).getBoundingClientRect();
          x2 = lineRect.left - panelRect.left;
          y2 = clampY(lineRect.top + lineRect.height / 2);
        }
        if (x2 <= x1) return;
        const midX = (x1 + x2) / 2;
        // 两端高度相同，控制点上下错开一点，连成明显的 S 形
        const bend = 7;
        const path = document.createElementNS(
          'http://www.w3.org/2000/svg',
          'path',
        );
        path.setAttribute(
          'd',
          `M ${x1} ${y1} C ${midX} ${y1 - bend}, ${midX} ${y2 + bend}, ${x2} ${y2}`,
        );
        if (key === activeStepKey) path.classList.add('is-active');
        group.appendChild(path);
      });
    });
  };

  /** 两栏块一一等高，按滚动比例跟手同步；只响应最后操作的那一栏。 */
  const syncScroll = (from: 'bubbles' | 'yaml') => {
    updateLinks();
    if (activeSide.current !== from) return;
    const box = bubblesRef.current;
    const body = yamlBodyRef.current;
    if (!box || !body) return;
    const source = from === 'bubbles' ? box : body;
    const target = from === 'bubbles' ? body : box;
    const sourceMax = source.scrollHeight - source.clientHeight;
    const targetMax = target.scrollHeight - target.clientHeight;
    if (sourceMax <= 0 || targetMax <= 0) return;
    const next = (source.scrollTop / sourceMax) * targetMax;
    if (Math.abs(target.scrollTop - next) < 1) return;
    target.scrollTop = next;
  };

  // 目录/气泡跳转后，两个面板各自滚到对应位置
  useEffect(() => {
    if (!highlightKey) return;
    updateLinks();
    if (activeStepKey) {
      document
        .getElementById(activeStepKey)
        ?.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }
    if (activeLineNos.size) {
      document
        .getElementById(`yaml-line-${Math.min(...activeLineNos)}`)
        ?.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }
  }, [highlightKey]);

  const set = (step: Step, patch: Partial<StepOption>) => {
    const key = `${step.case_index}:${step.index}`;
    onOptionChange(key, { ...(options[key] ?? {}), ...patch });
  };

  const setPanelRef = (node: HTMLDivElement | null) => {
    panelRef.current = node;
    // stepSplit 只需要同一块容器的宽度，复用同一个 DOM 引用
    (stepSplit.containerRef as { current: HTMLDivElement | null }).current = node;
  };

  return (
    <div className="qa-step-panel" ref={setPanelRef}>
      <svg className="qa-step-links" aria-hidden="true">
        <g ref={linksRef} />
      </svg>
      <div className="qa-step-pane" style={{ flex: `0 0 ${stepSplit.percent}%` }}>
        <div className="qa-step-head">
          <span className="qa-step-yaml-title">{t('步骤')}</span>
          <span className="qa-step-count">
            {t('{cases} 个用例 · {steps} 步', {
              cases: caseCount,
              steps: steps.length,
            })}
          </span>
        </div>
        <div
          ref={bubblesRef}
          className="qa-step-bubbles"
          onScroll={() => syncScroll('bubbles')}
          onPointerEnter={() => {
            activeSide.current = 'bubbles';
          }}
          onWheel={() => {
            activeSide.current = 'bubbles';
          }}
          onTouchStart={() => {
            activeSide.current = 'bubbles';
          }}
        >
          {blocks.map(({ key, row, stepKey, minHeight }) => {
            if (stepKey && row.step) {
              const step = row.step;
              const result = results.get(`${step.case_index}:${step.index}`);
              const opt = options[`${step.case_index}:${step.index}`] ?? {};
              const tone = STEP_COLORS[step.case_index % STEP_COLORS.length];
              const active =
                activeStepKey === stepKey ||
                activeCaseKey === `case-${step.case_index}`;
              return (
                <div
                  key={key}
                  id={stepKey}
                  data-block-key={key}
                  className={`qa-step-bubble${active ? ' is-active' : ''}`}
                  style={{ minHeight }}
                  onClick={() => onSelectStep?.(stepKey)}
                >
                  <div className="qa-step-bubble-head">
                    <span
                      className="qa-step-kind"
                      style={{ color: tone, background: `${tone}1f` }}
                    >
                      {stepKindLabel(step.kind)}
                    </span>
                    <span className="qa-step-ordinal">#{step.index + 1}</span>
                    <span className="qa-step-bubble-head-right">
                      {result && (
                        <Tooltip title={result.reason || result.status}>
                          <Tag
                            style={{ marginInlineEnd: 0 }}
                            color={
                              ['success', 'passed'].includes(result.status)
                                ? 'success'
                                : 'error'
                            }
                            icon={
                              ['success', 'passed'].includes(result.status) ? (
                                <CheckCircleOutlined />
                              ) : (
                                <CloseCircleOutlined />
                              )
                            }
                          >
                            {['success', 'passed'].includes(result.status)
                              ? t('通过')
                              : t('失败')}
                          </Tag>
                        </Tooltip>
                      )}
                      {onTrial && (
                        <Button
                          className="qa-step-trial"
                          size="small"
                          type="text"
                          icon={<PlayCircleOutlined />}
                          loading={trialBusy}
                          onClick={() => onTrial(step.case_index, step.index + 1)}
                        >
                          {t('试跑')}
                        </Button>
                      )}
                    </span>
                  </div>
                  <div className="qa-step-bubble-text">{step.text}</div>
                  <StepOptions
                    step={step}
                    value={opt}
                    datasources={datasources}
                    onChange={(patch) => set(step, patch)}
                  />
                </div>
              );
            }
            if (row.caseName) {
              const caseIndex = row.caseIndex ?? 0;
              const tone = STEP_COLORS[caseIndex % STEP_COLORS.length];
              return (
                <div
                  key={key}
                  id={`case-${caseIndex}`}
                  data-block-key={key}
                  className={`qa-step-group-title${
                    activeCaseKey === `case-${caseIndex}` ? ' is-active' : ''
                  }`}
                  style={{ minHeight }}
                >
                  <span
                    className="qa-step-group-index"
                    style={{ background: `${tone}22`, color: tone }}
                  >
                    {caseIndex + 1}
                  </span>
                  <span className="qa-step-group-name">{row.caseName}</span>
                </div>
              );
            }
            return (
              <div
                key={key}
                data-block-key={key}
                className="qa-step-filler"
                style={{ minHeight }}
              />
            );
          })}
        </div>
      </div>

      <div
        className="qa-split-handle"
        {...stepSplit.handleProps}
        style={{ color: token.colorTextTertiary }}
        aria-label={t('调整步骤宽度')}
      />

      <div
        className={`qa-step-yaml${
          validation ? (validation.ok ? ' is-ok' : ' is-error') : ''
        }`}
      >
        <div className="qa-step-yaml-head">
          <Space size={6}>
            <span className="qa-step-yaml-title">{t('YAML')}</span>
            {validation?.ok && (
              <Tag color="success" style={{ marginInlineEnd: 0 }}>
                {t('{n} 个用例', { n: validation.case_count })}
              </Tag>
            )}
            {validation && !validation.ok && (
              <Tooltip
                title={
                  <ul style={{ margin: 0, paddingLeft: 16 }}>
                    {validation.errors.map((error, index) => (
                      <li key={index}>{error}</li>
                    ))}
                  </ul>
                }
              >
                <Tag color="error" style={{ marginInlineEnd: 0 }}>
                  {t('校验不通过')}
                </Tag>
              </Tooltip>
            )}
          </Space>
          {onClearYaml && (
            <Tooltip title={t('清空 YAML')}>
              <Button
                type="text"
                size="small"
                icon={<DeleteOutlined />}
                onClick={onClearYaml}
              />
            </Tooltip>
          )}
        </div>
        <div
          ref={yamlBodyRef}
          className="qa-step-yaml-body"
          onScroll={() => syncScroll('yaml')}
          onPointerEnter={() => {
            activeSide.current = 'yaml';
          }}
          onWheel={() => {
            activeSide.current = 'yaml';
          }}
          onTouchStart={() => {
            activeSide.current = 'yaml';
          }}
        >
          {blocks.map(({ key, row, minHeight }) => (
            <div
              key={key}
              data-yaml-key={key}
              className="qa-yaml-block"
              style={{ minHeight: blockHeights[key] ?? minHeight }}
            >
              {row.lines.map((line) => (
                <div
                  key={line.no}
                  id={`yaml-line-${line.no}`}
                  className={`qa-yaml-line${
                    activeLineNos.has(line.no) ? ' is-active' : ''
                  }`}
                >
                  <span className="qa-yaml-no">{line.no}</span>
                  <span className="qa-yaml-text">{line.text || ' '}</span>
                </div>
              ))}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

function StepOptions({
  step,
  value,
  datasources,
  onChange,
}: {
  step: Step;
  value: StepOption;
  datasources: ProjectDataSource[];
  onChange: (patch: Partial<StepOption>) => void;
}) {
  if (
    !['aiAct', 'aiWaitFor', 'aiAssert', 'upload', 'download', 'dbAssert', 'capture'].includes(
      step.kind,
    )
  ) {
    return null;
  }
  if (step.kind === 'capture') {
    return (
      <CaptureFields
        step={step}
        value={value}
        datasources={datasources}
        onChange={onChange}
      />
    );
  }
  if (step.kind === 'dbAssert') {
    return (
      <DbAssertFields
        step={step}
        value={value}
        datasources={datasources}
        onChange={onChange}
      />
    );
  }
  if (step.kind === 'upload') {
    const filesValue =
      value.files ??
      value.file ??
      (step.files?.length ? step.files.join(', ') : (step.file ?? ''));
    return (
      <Space direction="vertical" size={2} style={{ marginTop: 4, width: '100%' }}>
        <Input
          size="small"
          placeholder={t('上传动作描述（prompt）')}
          value={value.prompt ?? step.prompt ?? step.text}
          onChange={(event) => onChange({ prompt: event.target.value })}
        />
        <Input
          size="small"
          placeholder={t('文件 key，多个用逗号分隔')}
          value={filesValue}
          onChange={(event) => onChange({ files: event.target.value, file: undefined })}
        />
      </Space>
    );
  }
  if (step.kind === 'download') {
    return (
      <Space direction="vertical" size={2} style={{ marginTop: 4, width: '100%' }}>
        <Input
          size="small"
          placeholder={t('触发下载的动作（trigger）')}
          value={value.trigger ?? step.trigger ?? step.text}
          onChange={(event) => onChange({ trigger: event.target.value })}
        />
        <Space size={6} wrap>
          <Input
            size="small"
            style={{ width: 190 }}
            placeholder={t('期望文件名（可选）')}
            value={value.filename ?? step.filename ?? ''}
            onChange={(event) => onChange({ filename: event.target.value })}
          />
          <InputNumber
            size="small"
            min={0}
            style={{ width: 120 }}
            placeholder={t('最小字节')}
            value={value.minBytes ?? step.minBytes ?? undefined}
            onChange={(minBytes) => onChange({ minBytes })}
          />
          <InputNumber
            size="small"
            min={1000}
            max={600000}
            step={1000}
            style={{ width: 140 }}
            placeholder={t('超时 ms')}
            value={value.timeoutMs ?? step.timeoutMs ?? undefined}
            onChange={(timeoutMs) => onChange({ timeoutMs })}
          />
          <Input
            size="small"
            style={{ width: 190 }}
            placeholder={t('保存文件名（可选）')}
            value={value.saveAs ?? step.saveAs ?? ''}
            onChange={(event) => onChange({ saveAs: event.target.value })}
          />
        </Space>
      </Space>
    );
  }
  return (
    <Space direction="vertical" size={2} style={{ marginTop: 4, width: '100%' }}>
      {step.kind === 'aiAct' && (
        <Space size={8} wrap>
          <span style={{ fontSize: 11 }}>
            {t('缓存')}{' '}
            <Switch
              size="small"
              checked={value.cache ?? step.cacheable ?? false}
              onChange={(checked) => onChange({ cache: checked })}
            />
          </span>
          <span style={{ fontSize: 11 }}>
            {t('深度定位')}{' '}
            <Switch
              size="small"
              checked={value.deep ?? step.deepLocate ?? false}
              onChange={(checked) => onChange({ deep: checked })}
            />
          </span>
          <Select
            size="small"
            style={{ width: 96 }}
            value={value.effort ?? step.effort ?? 'balance'}
            options={[
              { value: 'fast', label: 'fast' },
              { value: 'balance', label: 'balance' },
              { value: 'deepThink', label: 'deepThink' },
            ]}
            onChange={(effort) => onChange({ effort })}
          />
        </Space>
      )}
      {step.kind === 'aiWaitFor' && (
        <InputNumber
          size="small"
          min={1000}
          max={600000}
          step={1000}
          style={{ width: 140 }}
          placeholder={t('超时 ms（默认 15000）')}
          value={value.timeoutMs ?? step.timeoutMs ?? undefined}
          onChange={(timeoutMs) => onChange({ timeoutMs })}
        />
      )}
      {step.kind === 'aiAssert' && (
        <Input
          size="small"
          placeholder={t('失败文案（可选）')}
          value={value.message ?? step.message ?? ''}
          onChange={(event) => onChange({ message: event.target.value })}
        />
      )}
      <Input
        size="small"
        placeholder={t('单步上下文 / 额外约束（可选）')}
        value={value.context ?? step.context ?? ''}
        onChange={(event) => onChange({ context: event.target.value })}
      />
    </Space>
  );
}