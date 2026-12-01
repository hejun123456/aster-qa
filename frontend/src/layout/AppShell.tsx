import { useEffect, useState } from 'react';
import { Link, Outlet, useLocation, useNavigate } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { App, Button, Dropdown, Form, Input, Modal, Select, Space, theme } from 'antd';
import { ProLayout } from '@ant-design/pro-components';
import {
  AppstoreOutlined,
  BarChartOutlined,
  ClusterOutlined,
  DashboardOutlined,
  FileSearchOutlined,
  MoonOutlined,
  PlayCircleOutlined,
  ProfileOutlined,
  SunOutlined,
  TeamOutlined,
  UserOutlined,
} from '@ant-design/icons';
import { getTeams } from '../api/teams';
import { changePassword } from '../api/auth';
import { apiError } from '../api/client';
import { useAuth } from '../auth/AuthContext';
import { getActiveTeamId, setActiveTeamId } from '../storage';
import { TeamProvider } from '../team/TeamContext';
import { useTheme } from '../theme/ThemeContext';
import UserAvatar from '../components/UserAvatar';
import AgentPresence from '../components/AgentPresence';
import ReleaseNotesButton from '../components/ReleaseNotesButton';
import LocaleSwitch from '../i18n/LocaleSwitch';
import { getLocale, t } from '../i18n';

const TITLE = 'Aster QA';

// 菜单要复数（Systems / Test tasks），而正文里的「系统」是单数表头，故单独一张表
const NAV_EN: Record<string, string> = {
  工作台: 'Dashboard',
  系统: 'Systems',
  功能: 'Features',
  测试任务: 'Test tasks',
  执行记录: 'Executions',
  统计: 'Stats',
  测试团队: 'Test teams',
  人员: 'Users',
  执行器: 'Runners',
};

// 入口顺序按使用频率：干活（系统/任务/执行）在前，组织和配置（测试团队/人员）在后
const menuRoutes = [
  { path: '/', name: '工作台', icon: <DashboardOutlined /> },
  { path: '/projects', name: '系统', icon: <AppstoreOutlined /> },
  { path: '/features', name: '功能', icon: <ProfileOutlined /> },
  { path: '/tasks', name: '测试任务', icon: <FileSearchOutlined /> },
  { path: '/executions', name: '执行记录', icon: <PlayCircleOutlined /> },
  { path: '/stats', name: '统计', icon: <BarChartOutlined /> },
  { path: '/teams', name: '测试团队', icon: <TeamOutlined /> },
  { path: '/users', name: '人员', icon: <UserOutlined /> },
];

/** 详情页（/teams/:id、/runs/:id …）也要让父菜单保持高亮。 */
// 切换测试团队后，详情页里的数据不属于新团队，回到对应列表重新选择
const DETAIL_REDIRECTS: Array<[RegExp, string]> = [
  [/^\/projects\/[^/]+/, '/projects'],
  [/^\/features\/[^/]+/, '/features'],
  [/^\/cases\//, '/features'],
  [/^\/tasks\/[^/]+/, '/tasks'],
  [/^\/executions\/[^/]+/, '/executions'],
  [/^\/runs\//, '/executions'],
  [/^\/teams\/[^/]+/, '/teams'],
];

const MENU_PREFIXES = [
  '/projects',
  '/features',
  '/teams',
  '/users',
  '/tasks',
  '/executions',
  '/runs',
  '/stats',
  '/workers',
  '/release-notes',
];

/**
 * 应用外壳：Ant Design Pro 的 ProLayout（浅色侧栏 + 顶栏），
 * 菜单/折叠/响应式都由 Pro 提供，这里只补三件事：测试团队切换、主题切换、用户菜单。
 */
export default function AppShell() {
  const { user, logout } = useAuth();
  const { message } = App.useApp();
  const { isDark, toggle } = useTheme();
  const { token } = theme.useToken();
  const location = useLocation();
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const { data: teams = [] } = useQuery({ queryKey: ['teams'], queryFn: getTeams });
  const [activeTeam, setActiveTeam] = useState<string | null>(getActiveTeamId());
  const [pwdOpen, setPwdOpen] = useState(false);
  const [form] = Form.useForm<{ old_password: string; new_password: string }>();

  // 首次进入或当前测试团队失效时，落到第一个测试团队
  useEffect(() => {
    if (teams.length === 0) return;
    if (!activeTeam || !teams.some((t) => t.id === activeTeam)) {
      const first = teams[0].id;
      setActiveTeam(first);
      setActiveTeamId(first);
    }
  }, [teams, activeTeam]);

  function onSwitchTeam(id: string | null) {
    if (!id) return;
    setActiveTeam(id);
    setActiveTeamId(id);
    // 切测试团队只换数据范围，不把人踢到测试团队页；详情页先回到列表，避免残留旧团队数据
    queryClient.invalidateQueries();
    const redirect = DETAIL_REDIRECTS.find(([pattern]) =>
      pattern.test(location.pathname),
    );
    if (redirect) navigate(redirect[1]);
  }

  const pwdMutation = useMutation({
    mutationFn: (v: { old_password: string; new_password: string }) =>
      changePassword(v.old_password, v.new_password),
    onSuccess: () => {
      message.success(t('密码修改成功，请重新登录'));
      setPwdOpen(false);
      form.resetFields();
      void logout();
    },
    onError: (e) => message.error(apiError(e)),
  });

  const activePath = MENU_PREFIXES.find((p) => location.pathname.startsWith(p)) ?? '/';
  const canSeeWorkers = user?.teams.some((t) => t.role !== 'member') ?? false;
  const routes = (
    canSeeWorkers
      ? [
          ...menuRoutes.slice(0, 5),
          { path: '/workers', name: '执行器', icon: <ClusterOutlined /> },
          ...menuRoutes.slice(5),
        ]
      : menuRoutes
  ).map((item) => ({
    ...item,
    name: getLocale() === 'en' ? (NAV_EN[item.name] ?? t(item.name)) : item.name,
  }));

  return (
    <>
      <ProLayout
        title={TITLE}
        logo={<AgentPresence size={48} />}
        layout="mix"
        navTheme="light"
        siderWidth={226}
        fixSiderbar
        fixedHeader
        breadcrumbRender={false}
        location={{ pathname: location.pathname }}
        route={{ path: '/', routes }}
        // 页面自己用 PageContainer 控制留白，外层不要再加一层，否则内容会缩进两次
        contentStyle={{ padding: 0 }}
        menuItemRender={(item, dom) => (
          <Link
            to={item.path ?? '/'}
            className={item.path === activePath ? 'qa-menu-active' : undefined}
          >
            {dom}
          </Link>
        )}
        // mix 布局的 logo 在顶栏，侧栏再来一份就重复了
        menuHeaderRender={false}
        actionsRender={() => [
          <Select
            key="team"
            variant="borderless"
            style={{ minWidth: 150 }}
            value={activeTeam ?? undefined}
            placeholder={t('选择测试团队')}
            onChange={onSwitchTeam}
            options={teams.map((item) => ({ value: item.id, label: item.name }))}
          />,
          <LocaleSwitch key="locale" />,
          <Button
            key="theme"
            type="text"
            aria-label={t('切换主题')}
            icon={isDark ? <SunOutlined /> : <MoonOutlined />}
            onClick={toggle}
          />,
          <ReleaseNotesButton key="release-notes" />,
        ]}
        avatarProps={{
          render: () => (
            <Dropdown
              menu={{
                items: [
                  { key: 'pwd', label: t('修改密码') },
                  { type: 'divider' },
                  { key: 'logout', label: t('退出登录') },
                ],
                onClick: ({ key }) => {
                  if (key === 'pwd') setPwdOpen(true);
                  else if (key === 'logout') void logout();
                },
              }}
            >
              <Space align="center" style={{ cursor: 'pointer', paddingInline: 4, height: 40 }}>
                <UserAvatar
                  avatar={user?.avatar}
                  name={user?.display_name || user?.username}
                  size={30}
                />
                <span style={{ color: token.colorText }}>{user?.display_name || user?.username}</span>
              </Space>
            </Dropdown>
          ),
        }}
        token={{
          sider: {
            colorMenuBackground: token.colorBgContainer,
            colorTextMenu: token.colorTextSecondary,
            colorTextMenuSelected: token.colorPrimary,
            colorBgMenuItemSelected: token.colorPrimaryBg,
            colorBgMenuItemHover: token.colorFillQuaternary,
          },
          header: {
            colorBgHeader: token.colorBgContainer,
            colorHeaderTitle: token.colorText,
          },
        }}
      >
        {/* 当前测试团队只在这里提供，页面不再各存一份 */}
        <TeamProvider value={{ teamId: activeTeam, setTeamId: onSwitchTeam }}>
          <Outlet />
        </TeamProvider>
      </ProLayout>

      <Modal
        title={t('修改密码')}
        open={pwdOpen}
        onCancel={() => setPwdOpen(false)}
        onOk={() => form.submit()}
        confirmLoading={pwdMutation.isPending}
        forceRender
      >
        <Form form={form} layout="vertical" onFinish={(v) => pwdMutation.mutate(v)} preserve={false}>
          <Form.Item
            name="old_password"
            label={t('当前密码')}
            rules={[{ required: true, message: t('请输入当前密码') }]}
          >
            <Input.Password autoComplete="current-password" />
          </Form.Item>
          <Form.Item
            name="new_password"
            label={t('新密码')}
            rules={[{ required: true, message: t('请输入新密码') }]}
          >
            <Input.Password autoComplete="new-password" />
          </Form.Item>
        </Form>
      </Modal>
    </>
  );
}
