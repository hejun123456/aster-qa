/**
 * 版本公告随前端一起发版，没有后端和后台界面。
 * 规则见 CONTRIBUTING.md「版本公告」：
 * - 数组从新到旧，第一条是最新版本；
 * - 最新一条的 version 必须等于 frontend/package.json 的 version（vite.config.ts 会校验）。
 */

export type ReleaseCategory = 'feature' | 'improvement' | 'fix';

export interface ReleaseNoteItem {
  category: ReleaseCategory;
  title: string;
  description: string;
}

export interface ReleaseNote {
  /** 语义化版本，如 0.3.0 */
  version: string;
  /** YYYY-MM-DD */
  date: string;
  items: ReleaseNoteItem[];
}

export const RELEASE_NOTES: ReleaseNote[] = [
  {
    version: '0.6.6',
    date: '2026-12-01',
    items: [
      {
        category: 'feature',
        title: '功能列表成为独立菜单',
        description:
          '侧边栏新增「功能」：按当前测试团队的系统汇总功能，可按系统过滤、按名称或需求编号搜索，并支持新建、编辑、删除和设置上级功能，不用再逐层进入系统详情。',
      },
      {
        category: 'improvement',
        title: 'AI 生成用例界面重排',
        description:
          '目录、步骤、YAML 拆成三个独立区域，都能拖动调宽；步骤改成气泡卡片，和右侧 YAML 行块等高、滚动联动，选中时气泡与对应代码一起高亮。',
      },
      {
        category: 'feature',
        title: '保存用例可填写版本说明',
        description:
          '手工编辑和 AI 生成保存时都可以填写版本说明，记录在版本历史里，方便查看和回滚。',
      },
      {
        category: 'fix',
        title: '手工修改的 YAML 不再被覆盖',
        description:
          '在编辑页手工改完并保存后回到 AI 修改界面，会以数据库里的最新 YAML 为准，不再用旧草稿覆盖手工内容。',
      },
      {
        category: 'fix',
        title: '切换团队时回到列表并刷新',
        description:
          '在用例、系统、任务等详情页切换顶部测试团队时，会回到对应列表重新加载，不再残留上一个团队的数据。',
      },
    ],
  },
  {
    version: '0.6.5',
    date: '2026-12-01',
    items: [
      {
        category: 'feature',
        title: '执行器页面可以查看正在跑的任务',
        description:
          '执行器列表新增「当前任务」，显示每个执行器占用的 run、所属项目、已运行时长和用例进度；进度按已跑完的用例数计算，准备阶段显示「准备中」。',
      },
    ],
  },
  {
    version: '0.6.4',
    date: '2026-12-01',
    items: [
      {
        category: 'feature',
        title: '环境可以选择网络出口（VPN）',
        description:
          '编辑环境时新增「网络出口」下拉，需要访问内网的项目直接选对应的 VPN，不用再改部署配置；环境列表会显示当前出口。出口清单由管理员在部署时维护，界面上只显示名称。',
      },
      {
        category: 'fix',
        title: '执行与探活使用环境选择的出口',
        description:
          '环境选了出口后，执行器探活和用例执行都会走这条线路；需要账号密码的 SOCKS 出口也能直接使用。',
      },
      {
        category: 'fix',
        title: '关闭思考按模型族生效',
        description:
          '「关闭思考」现在会同时带 reasoning_effort 和 chat_template_kwargs，Qwen 等模型能真正关闭；GLM 系列因网关限制会保持思考分离，避免推理写进正文后不再生成 YAML。',
      },
      {
        category: 'fix',
        title: '环境探活更宽容',
        description:
          '门户首屏只出标题、正文还没渲染时不再判红；经 VPN 偶发超时也会自动重试一次，减少状态灯误报。',
      },
      {
        category: 'improvement',
        title: '用例目录宽度自适应',
        description:
          '新建/修改用例页左侧的「目录」跟随拖拽条实时重排，拖宽后步骤文字会显示更多，不再固定在旧宽度截断。',
      },
    ],
  },
  {
    version: '0.6.3',
    date: '2026-11-30',
    items: [
      {
        category: 'feature',
        title: '单用例试跑可以切换环境',
        description:
          '试跑面板新增环境选择，默认使用项目默认环境，也可以切换到项目里的其它环境再试跑；试跑不会计入统计。',
      },
      {
        category: 'fix',
        title: '试跑固定使用项目默认环境',
        description:
          '单用例试跑没有环境选择器，现在明确按「项目默认环境」解析：默认环境改过名字、或项目里恰好有同名环境，都不会跑错环境。',
      },
    ],
  },
  {
    version: '0.6.2',
    date: '2026-11-30',
    items: [
      {
        category: 'fix',
        title: '默认环境改名时不再误报地址错误',
        description:
          '默认环境的地址跟随系统 Base URL、表单里是禁用的；之前提交改名会连带提交原地址并被误判为「修改地址」。现在原样提交视为未修改。',
      },
      {
        category: 'fix',
        title: '滚动升级时不再误杀正在执行的用例',
        description:
          '执行器收到退出通知后会先把手上的用例跑完，这期间继续保持心跳；不会再被执行器的失联回收误判，把正在跑的用例标成失败。',
      },
    ],
  },
  {
    version: '0.6.1',
    date: '2026-11-30',
    items: [
      {
        category: 'improvement',
        title: '环境畅通状态不再被网络抖动误判',
        description:
          '执行器打开被测地址时，遇到连接被重置、隧道重连这类瞬时错误会自动再试一次；只有连续失败才会把环境标成不可用。',
      },
    ],
  },
  {
    version: '0.6.0',
    date: '2026-11-30',
    items: [
      {
        category: 'feature',
        title: '环境改名不再影响执行',
        description:
          '环境名只用于展示，任务绑定的是环境自身的编码：默认环境和普通环境都可以随时改名，已有任务、定时执行和跨系统任务都不受影响。',
      },
    ],
  },
  {
    version: '0.5.5',
    date: '2026-11-30',
    items: [
      {
        category: 'improvement',
        title: '执行前检查更快',
        description:
          '最近 10 分钟内已经检查过的环境直接沿用结果，不再每次点执行都要等浏览器现场打开一遍。',
      },
      {
        category: 'fix',
        title: '环境畅通检查不再误判加载较慢的系统',
        description:
          '首屏需要十几秒的内网系统之前会被误判为「打不开」，现在会等页面真正加载完再下结论。',
      },
    ],
  },
  {
    version: '0.5.4',
    date: '2026-11-30',
    items: [
      {
        category: 'feature',
        title: '执行卡住时可以强制结束',
        description:
          '执行详情新增「强制结束」，团队 owner 或管理员可用。执行器在线时会先终止进程；执行器已经失联时直接把记录置为失败，已产生的用例结果会保留。',
      },
      {
        category: 'feature',
        title: '执行前检查会真实打开被测系统',
        description:
          '地址检查改由执行器用浏览器实际打开页面，不只是探测能不能连上；页面能打开但白屏、脚本加载失败也能在开始执行前发现。需要经代理访问的内网系统也不再误报连接超时。',
      },
      {
        category: 'feature',
        title: '环境列表显示畅通状态',
        description:
          '环境名旁新增状态点：绿色表示执行器能正常打开，黄色表示打不开或页面没有内容。每 5 分钟自动刷新，悬停可以看到具体原因和检查时间。',
      },
      {
        category: 'improvement',
        title: '浏览器代理改为平台统一配置',
        description:
          '环境里不再需要填写浏览器代理，平台会按被测地址自动选择出口；环境表单和列表里的代理配置项已经移除，此前配置过的环境继续有效。',
      },
      {
        category: 'fix',
        title: '执行器掉线后不再留下一直「执行中」的记录',
        description:
          '执行器卡死或失联时，平台会自动把它的执行收尾为失败并写明原因，不需要再手动处理。',
      },
      {
        category: 'fix',
        title: '刚结束的执行可以直接看到报告',
        description:
          '报告生成需要一点时间，之前在这期间打开会一直停在「报告不可用」。现在页面会自动刷新，报告生成完成后直接显示。',
      },
    ],
  },
  {
    version: '0.5.3',
    date: '2026-11-27',
    items: [
      {
        category: 'feature',
        title: '环境支持浏览器代理',
        description:
          '每个测试环境可以单独配置浏览器出站代理，适合通过 aTrust 等 VPN 访问内网系统。代理只作用于浏览器，模型调用和数据库连接不受影响。',
      },
      {
        category: 'improvement',
        title: '功能列表支持按名称和创建人筛选',
        description:
          '项目详情里的功能列表可以按功能名称搜索，也可以按创建人筛选；子功能命中时会保留父级路径。',
      },
    ],
  },
  {
    version: '0.5.2',
    date: '2026-11-27',
    items: [
      {
        category: 'improvement',
        title: 'AI 生成用例支持 XPath 精准定位',
        description:
          '在对话里给出 XPath 时，AI 会把它写进单元素动作步骤的 options.xpath，适合元素难找、页面遮挡或要求稳定点击的场景。XPath 命中时优先使用，未命中仍会按描述自动定位。',
      },
    ],
  },
  {
    version: '0.5.1',
    date: '2026-11-27',
    items: [
      {
        category: 'feature',
        title: '测试任务按创建人筛选',
        description:
          '测试任务列表新增「创建人」列，可以按创建人筛选，也可以一键只看自己的任务，找自己的任务不用再翻列表。',
      },
      {
        category: 'feature',
        title: '执行记录按执行人筛选',
        description:
          '执行记录新增「执行人」筛选和「我的执行」快捷入口，可以直接筛出自己触发或执行过的记录。',
      },
      {
        category: 'improvement',
        title: '创建人可以管理自己的任务',
        description:
          '编辑和删除测试任务不再只限管理员：任务创建人也可以编辑或删除自己创建的任务；团队 owner / admin 仍可管理全部任务。',
      },
    ],
  },
  {
    version: '0.5.0',
    date: '2026-11-27',
    items: [
      {
        category: 'feature',
        title: '跨功能用例依赖编排',
        description:
          '把需要按顺序执行的用例编成一个可复用的编排：可以跨功能选用例、设置前置依赖，无依赖的分支并行执行；前置失败时后续用例标记为「被前置阻塞」并计入失败。未加入编排的用例仍按原有分片并发执行，任务可以直接套用编排，也可以只重跑失败/阻塞的子图。',
      },
      {
        category: 'feature',
        title: '编排图编辑器与版本历史',
        description:
          '编排编辑器支持图和表格两种视图；图里可以拖动节点、连线、自动布局。每次保存或回滚都会生成一个版本，可在「版本历史」里查看和回滚，已套用的任务不受后续修改影响。',
      },
      {
        category: 'feature',
        title: '节点间数据传递',
        description:
          '新增「记录变量」步骤，可以从页面或数据库读取一个值，依赖它的节点用 ${变量名} 直接引用。例如先取订单号，再用订单号查询数据库或定位页面元素。',
      },
      {
        category: 'feature',
        title: '条件分支与循环',
        description:
          '编排节点可以设置简单条件（等于、不等于、包含、大于、小于），条件不满足时跳过该节点及下游，不按失败统计；也可以设置固定重复次数，按顺序执行多轮，前一轮记录的值会传给下一轮。',
      },
      {
        category: 'feature',
        title: '按环境的测试文件库',
        description:
          '在环境里上传图片、PDF、Excel 等测试文件，用例用 upload 节点按 key 引用；同一个 key 在不同环境可以指向不同文件。download 节点可以等待下载、校验文件名和大小，下载产物会保留在执行记录里。',
      },
      {
        category: 'feature',
        title: '数据库比对',
        description:
          '按环境配置 MySQL、OceanBase（MySQL 模式）或 PostgreSQL 只读连接，用例用 dbAssert 节点把页面取值和数据库列值做精确或带容差的比较。密码加密存储，只注入执行进程。',
      },
      {
        category: 'feature',
        title: '环境登录会话复用',
        description:
          '在环境里指定登录用例和可选的检查用例，执行时复用该环境的浏览器登录状态；会话失效会自动重新登录，并可选择自动重试失败用例。',
      },
      {
        category: 'improvement',
        title: '执行记录绑定实际执行的用例版本',
        description:
          '每条执行结果都会记录本次真正执行的 YAML 版本，从执行记录打开的是那一版，不会跳到最新版本。',
      },
      {
        category: 'improvement',
        title: '用例编辑器更好用',
        description:
          '步骤和 YAML 逐行对照，可以拖动调整列宽、按目录定位、对单步试跑；上传、下载、数据库比对、记录变量等步骤都有对应的可视化字段。',
      },
      {
        category: 'fix',
        title: '登录会话检查更准确',
        description:
          '检查用例只验证到部分页面时，不再被误判为会话失效；会话错误提示也不会再把弹窗撑破。',
      },
      {
        category: 'fix',
        title: '编辑与上传界面修复',
        description:
          '记录变量步骤的参数行在窄栏下不再溢出；上传测试文件的弹窗现在会正确显示在文件列表之上。',
      },
    ],
  },
  {
    version: '0.4.0',
    date: '2026-11-25',
    items: [
      {
        category: 'feature',
        title: '环境变量支持随机值',
        description:
          '环境变量现在可以选择固定值、随机字符串或随机数字，并设置 1–128 位长度；每次执行自动生成，适合手机号、验证码、编号等测试数据。',
      },
      {
        category: 'improvement',
        title: '执行记录显示执行人',
        description:
          '执行记录列表新增「执行人」列，可以直接看到这次执行由谁触发。',
      },
    ],
  },
  {
    version: '0.3.0',
    date: '2026-11-24',
    items: [
      {
        category: 'feature',
        title: '新建测试任务时可以精确选择功能或用例',
        description:
          '任务的功能选择器现在会展开到用例：勾选功能会包含其下所有启用用例，也可以只勾单条用例；每条用例旁会显示 P0–P3 优先级。',
      },
      {
        category: 'improvement',
        title: '选择系统后自动过滤功能树',
        description:
          '在新建任务里先选系统，功能树只显示该系统；如果先选了功能再切换系统，会提示并移除其它系统的选择，避免建出范围混乱的任务。',
      },
    ],
  },
];

export const LATEST_RELEASE_VERSION: string | null = RELEASE_NOTES[0]?.version ?? null;