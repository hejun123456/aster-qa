import { useEffect, useMemo, useState, type Key } from 'react';
import {
  App,
  Button,
  Form,
  Input,
  Modal,
  Popconfirm,
  Select,
  Space,
  Tag,
  TreeSelect,
  Typography,
} from 'antd';
import { PageContainer } from '@ant-design/pro-components';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { FolderOpenOutlined, PlusOutlined } from '@ant-design/icons';
import { Link } from 'react-router-dom';
import {
  createFeature,
  deleteFeature,
  getFeatures,
  updateFeature,
} from '../api/features';
import { getProjects } from '../api/projects';
import { apiError } from '../api/client';
import { useActiveTeam } from '../team/TeamContext';
import QaTable from '../components/QaTable';
import {
  buildFeatureTree,
  descendantIds,
  filterFeatureTree,
  type FeatureNode,
} from '../lib/featureTree';
import { t } from '../i18n';
import { byText } from '../lib/table';
import type { Feature } from '../api/types';

interface FeatureFormValues {
  name: string;
  description?: string;
  requirement_ids?: string;
  parent_id?: string | null;
}

interface ParentOption {
  value: string;
  title: string;
  children?: ParentOption[];
}

/** 功能列表：按当前团队第一个系统默认展示，树形展示父子关系，支持增改删。 */
export default function Features() {
  const { message } = App.useApp();
  const { teamId } = useActiveTeam();
  const queryClient = useQueryClient();
  const [systemId, setSystemId] = useState<string | undefined>();
  const [keyword, setKeyword] = useState('');
  const [formOpen, setFormOpen] = useState(false);
  const [editing, setEditing] = useState<Feature | null>(null);
  const [expandedKeys, setExpandedKeys] = useState<Key[]>([]);
  const [form] = Form.useForm<FeatureFormValues>();

  const { data: projects = [] } = useQuery({
    queryKey: ['projects', teamId],
    queryFn: () => getProjects(teamId as string),
    enabled: Boolean(teamId),
  });

  // 系统过滤不能为空：团队切换后落到第一个系统
  useEffect(() => {
    if (projects.length === 0) return;
    if (!systemId || !projects.some((project) => project.id === systemId)) {
      setSystemId(projects[0].id);
    }
  }, [projects, systemId]);
  const activeSystemId = systemId ?? projects[0]?.id;
  const activeSystem = projects.find((project) => project.id === activeSystemId);

  const { data: features = [], isLoading } = useQuery({
    queryKey: ['features', activeSystemId],
    queryFn: () => getFeatures(activeSystemId as string),
    enabled: Boolean(activeSystemId),
  });

  const tree = useMemo(() => buildFeatureTree(features), [features]);
  // 树形表格默认展开全部：数据异步返回后要再同步一次
  useEffect(() => {
    setExpandedKeys(features.map((feature) => feature.id));
  }, [features]);
  const filtered = useMemo(() => {
    const q = keyword.trim().toLowerCase();
    if (!q) return tree;
    return filterFeatureTree(tree, (node) =>
      `${node.name} ${node.requirement_ids ?? ''}`.toLowerCase().includes(q),
    );
  }, [tree, keyword]);

  const parentOptions = useMemo(() => {
    const blocked = editing
      ? new Set([editing.id, ...descendantIds(tree, editing.id)])
      : new Set<string>();
    const build = (nodes: FeatureNode[]): ParentOption[] =>
      nodes
        .filter((node) => !blocked.has(node.id))
        .map((node) => ({
          value: node.id,
          title: node.name,
          children: node.children ? build(node.children) : undefined,
        }));
    return build(tree);
  }, [tree, editing]);

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ['features', activeSystemId] });
    queryClient.invalidateQueries({ queryKey: ['team-features'] });
  };

  const save = useMutation({
    mutationFn: (values: FeatureFormValues) => {
      const payload = {
        name: values.name,
        description: values.description,
        requirement_ids: values.requirement_ids?.trim() || null,
        parent_id: values.parent_id ?? null,
      };
      return editing
        ? updateFeature(editing.id, payload)
        : createFeature(activeSystemId as string, payload);
    },
    onSuccess: () => {
      message.success(editing ? t('功能已更新') : t('功能已创建'));
      setFormOpen(false);
      invalidate();
    },
    onError: (e) => message.error(apiError(e)),
  });

  const remove = useMutation({
    mutationFn: (id: string) => deleteFeature(id),
    onSuccess: () => {
      message.success(t('功能已删除'));
      invalidate();
    },
    onError: (e) => message.error(apiError(e)),
  });

  const openCreate = () => {
    setEditing(null);
    form.resetFields();
    setFormOpen(true);
  };

  const openEdit = (feature: Feature) => {
    setEditing(feature);
    form.setFieldsValue({
      name: feature.name,
      description: feature.description ?? '',
      requirement_ids: feature.requirement_ids ?? '',
      parent_id: feature.parent_id,
    });
    setFormOpen(true);
  };

  return (
    <PageContainer
      ghost
      header={{
        title: t('功能'),
        subTitle: t('按系统维护功能；顶栏切换测试团队'),
        extra: [
          <Button
            key="create"
            type="primary"
            icon={<PlusOutlined />}
            disabled={!activeSystemId}
            onClick={openCreate}
          >
            {t('新建功能')}
          </Button>,
        ],
      }}
    >
      <Space size={8} wrap style={{ marginBottom: 12 }}>
        <Link to={`/projects/${activeSystemId ?? ''}`}>
          <Button icon={<FolderOpenOutlined />} disabled={!activeSystemId}>
            {t('系统详情')}
          </Button>
        </Link>
        <Select
          style={{ width: 220 }}
          placeholder={t('选择系统')}
          value={activeSystemId}
          onChange={setSystemId}
          options={projects.map((project) => ({
            value: project.id,
            label: project.name,
          }))}
        />
        <Input.Search
          allowClear
          style={{ width: 260 }}
          placeholder={t('搜索功能名或需求编号')}
          value={keyword}
          onChange={(event) => setKeyword(event.target.value)}
        />
      </Space>
      <QaTable<FeatureNode>
        rowKey="id"
        loading={isLoading}
        dataSource={filtered}
        pagination={false}
        expandable={{
          expandedRowKeys: expandedKeys,
          onExpandedRowsChange: (keys) => setExpandedKeys([...keys]),
        }}
        columns={[
          {
            title: t('功能'),
            dataIndex: 'name',
            sorter: byText<FeatureNode>((row) => row.name),
            render: (_, row) => <Link to={`/features/${row.id}`}>{row.name}</Link>,
          },
          {
            title: t('阶段'),
            dataIndex: 'stage',
            width: 110,
            render: (_, row) =>
              row.stage === 'released' ? (
                <Tag color="success">{t('正式')}</Tag>
              ) : (
                <Tag color="processing">{t('当前迭代')}</Tag>
              ),
          },
          {
            title: t('需求编号'),
            dataIndex: 'requirement_ids',
            render: (_, row) =>
              row.requirement_ids || (
                <Typography.Text type="secondary">-</Typography.Text>
              ),
          },
          {
            title: t('描述'),
            dataIndex: 'description',
            render: (_, row) =>
              row.description || (
                <Typography.Text type="secondary">-</Typography.Text>
              ),
          },
          {
            title: t('操作'),
            width: 150,
            render: (_, row) => (
              <Space>
                <Button size="small" onClick={() => openEdit(row)}>
                  {t('编辑')}
                </Button>
                <Popconfirm
                  title={t('删除这个功能？')}
                  description={t('功能下还有用例或子功能时会被拒绝。')}
                  onConfirm={() => remove.mutate(row.id)}
                >
                  <Button size="small" danger loading={remove.isPending}>
                    {t('删除')}
                  </Button>
                </Popconfirm>
              </Space>
            ),
          },
        ]}
      />

      <Modal
        title={editing ? t('编辑功能') : t('新建功能')}
        open={formOpen}
        onCancel={() => setFormOpen(false)}
        onOk={() => form.submit()}
        confirmLoading={save.isPending}
        forceRender
      >
        <Form
          form={form}
          layout="vertical"
          onFinish={(values) => save.mutate(values)}
          preserve={false}
        >
          <Form.Item label={t('所属系统')}>
            <Input
              disabled
              value={
                editing
                  ? (projects.find((project) => project.id === editing.project_id)
                      ?.name ?? '')
                  : (activeSystem?.name ?? '')
              }
            />
          </Form.Item>
          <Form.Item
            name="name"
            label={t('名称')}
            rules={[{ required: true, message: t('请输入功能名称') }]}
          >
            <Input />
          </Form.Item>
          <Form.Item
            name="parent_id"
            label={t('上级功能')}
            tooltip={t('留空表示顶层功能；执行时勾选父功能会包含其下所有子功能')}
          >
            <TreeSelect
              treeData={parentOptions}
              allowClear
              showSearch
              treeDefaultExpandAll
              treeNodeFilterProp="title"
              placeholder={t('留空表示顶层功能')}
            />
          </Form.Item>
          <Form.Item
            name="requirement_ids"
            label={t('需求编号')}
            tooltip={t('禅道/Jira 里的需求编号。一个功能对应多个需求时用逗号分隔，例如 ZENTAO-1234, PROJ-88')}
          >
            <Input placeholder={t('可留空；多个用逗号分隔')} allowClear />
          </Form.Item>
          <Form.Item name="description" label={t('描述')}>
            <Input.TextArea rows={3} />
          </Form.Item>
        </Form>
      </Modal>
    </PageContainer>
  );
}