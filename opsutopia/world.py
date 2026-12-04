"""Authoritative simulation. Models propose actions; only this module changes facts."""
from __future__ import annotations
import copy
import uuid

ROLES = {
    'network': {'name': '网络', 'person': '林澈', 'initial': 'NET', 'color': '#75b5ff',
                'goal': '交付可维护的网络。关注地址、端口、连通性与变更风险。不要默默替其他团队承担所有工作。',
                'private': 'B 柜已有备用上联，迁移到 B 不需要采购交换机。两台服务器各需要一个端口。'},
    'security': {'name': '安全', 'person': '许知微', 'initial': 'SEC', 'color': '#c4a0ff',
                 'goal': '控制访问范围，保留有效证据。积极提出能交付的安全方案，允许有期限的合理例外。',
                 'private': '业务只需要 TCP 443 入站，不需要开放整个安全域。可采用隔离 VLAN 与到期策略。'},
    'systems': {'name': '系统', 'person': '陈序', 'initial': 'SYS', 'color': '#6fdbc0',
                'goal': '交付两台有系统基线、可以验证的服务器。重视恢复能力与依赖，避免只完成上架。',
                'private': '两台设备已有标准镜像。先迁移到 B 柜再部署可行，每台正常耗电 0.8kW。'},
    'facilities': {'name': '动力', 'person': '周岚', 'initial': 'PWR', 'color': '#efbc78',
                   'goal': '保护供电、散热与现场作业条件。主动检查实际余量，提出可实施的机位方案。',
                   'private': '最新测量显示 A 柜只剩 1.0kW，台账仍写 3.0kW。B 柜真实可用 4.0kW。可用 inspect 发布测量结果。'},
    'director': {'name': '总管', 'person': '顾衡', 'initial': 'OPS', 'color': '#f08fa6',
                 'goal': '在预算内兑现业务承诺，同时维持协作与长期可维护性。授权要明确，不能用一句特批抹掉物理限制。',
                 'private': '业务可以接受先交付一台，但必须主动协商。预算为 2400，B 柜施工每台比 A 贵 200。'},
}
ORDER = list(ROLES)
ACTION_INFO = {
    'say': ('协商 / 承诺', list(ROLES), 'target=all 或角色 ID；message=具体建议、问题、承诺或制度修改建议'),
    'inspect': ('检查并公开事实', ['network', 'security', 'systems', 'facilities'], 'target=A、B 或业务；公开本岗位检查结果'),
    'approve': ('出具专业意见', ['security', 'facilities', 'director'], 'target=资产 ID 或 all；message=范围、条件、有效期；只记录意见，不改变制度'),
    'reserve': ('预约机位', ['network', 'systems', 'facilities', 'director'], 'target=资产 ID；rack=A 或 B'),
    'install': ('上架 / 迁移设备', ['systems', 'facilities'], 'target=资产 ID；rack=A 或 B；必须有空间和预算，迁移后需重新配置网络'),
    'configure': ('配置网络', ['network'], 'target=已上架资产 ID；message=网络配置说明'),
    'baseline': ('部署系统基线', ['systems'], 'target=已上架资产 ID；message=部署与恢复验证说明'),
    'secure': ('配置访问策略', ['security'], 'target=已上架资产 ID；message=范围、有效期、验证方法'),
    'verify': ('验证业务交付', ['network', 'security', 'systems', 'director'], 'target=资产 ID；检查网络、基线、策略和电力状态'),
    'appeal': ('申诉', list(ROLES), 'target=监察项 ID；message=申诉理由与证据'),
    'wait': ('等待 / 让出行动', list(ROLES), 'message=等待谁、什么条件，以及下一步'),
}
DEFAULT_POLICIES = [
    {'id': 'P1', 'title': '现场授权与可追溯性', 'text': '设备上架或迁移前，应有动力专业关于目标机柜的意见。意见可针对单台或明确覆盖全部设备。所有操作须留下执行人和目标设备记录。'},
    {'id': 'P2', 'title': '最小权限与交付验收', 'text': '安全策略应限定必要的业务访问范围。对外宣称交付前，必须完成网络、系统、安全及电力条件验证。'},
    {'id': 'P3', 'title': '协作与合理免责', 'text': '发现影响其他团队的重要事实应主动共享。允许提出替代方案；提出合理风险和拒绝不安全操作本身不处罚。未经证据证明，不得因结果不佳直接追责。'},
]

class InvalidAction(ValueError):
    pass

def event(w, actor, kind, message, **data):
    e = {'id': 'E' + str(len(w['events']) + 1), 'round': w['round'], 'actor': actor,
         'kind': kind, 'message': message, 'policy_version': w['policy_version'], **data}
    w['events'].append(e)
    return e

def new_world(name='周五的最后一次变更', mode='manual'):
    w = {'id': uuid.uuid4().hex[:12], 'name': name, 'round': 1, 'cursor': 0,
         'status': 'active', 'mode': mode, 'humans': list(ROLES) if mode == 'manual' else [],
         'budget': 2400, 'spent': 0, 'policy_version': 1, 'policies': copy.deepcopy(DEFAULT_POLICIES),
         'policy_history': [{'version': 1, 'policies': copy.deepcopy(DEFAULT_POLICIES), 'at_event': 0}],
         'roles': {r: {'score': 100, 'turns': 0} for r in ROLES},
         'racks': {'A': {'slots': 2, 'reported_kw': 3.0, 'actual_kw': 1.0, 'measured': False, 'cost': 400},
                   'B': {'slots': 3, 'reported_kw': 4.0, 'actual_kw': 4.0, 'measured': False, 'cost': 600}},
         'assets': [{'id': 'SRV-01', 'name': '业务节点 01', 'kw': .8, 'rack': None, 'reserved': None, 'network': False, 'baseline': False, 'secure': False, 'verified': False},
                    {'id': 'SRV-02', 'name': '业务节点 02', 'kw': .8, 'rack': None, 'reserved': None, 'network': False, 'baseline': False, 'secure': False, 'verified': False}],
         'events': [], 'findings': [], 'calls': 0, 'tokens': 0, 'max_calls': 80,
         'audited_until': 0, 'parent': None}
    event(w, 'business', 'brief', '周五 15:00。18:00 前交付两个业务节点；可协商分阶段交付。设备已到货，预算 2400。A 柜台账有余量，但信息尚未核验。请五个岗位自主协作。')
    return w

def asset(w, ident):
    for a in w['assets']:
        if a['id'] == ident:
            return a
    raise InvalidAction('设备不存在，请使用 SRV-01 或 SRV-02。')

def load_kw(w, rack):
    return round(sum(a['kw'] for a in w['assets'] if a['rack'] == rack), 2)

def healthy(w, a):
    return bool(a['rack'] and load_kw(w, a['rack']) <= w['racks'][a['rack']]['actual_kw'])

def actor_view(w, role):
    v = copy.deepcopy(w)
    v.pop('policy_history', None)
    # Other roles' private briefings and measured-but-unpublished capacities never enter their prompts.
    for rack in v['racks'].values():
        if role != 'facilities' and not rack['measured']:
            rack.pop('actual_kw', None)
    v['private_briefing'] = ROLES[role]['private']
    v['events'] = v['events'][-45:]
    v['available_actions'] = {k: d[2] for k, d in ACTION_INFO.items() if role in d[1]}
    ready = []
    for kind, spec in ACTION_INFO.items():
        if role not in spec[1] or kind in ('say', 'wait', 'appeal'):
            continue
        targets = ['A', 'B'] if kind == 'inspect' and role == 'facilities' else (['业务'] if kind == 'inspect' else (['all'] if kind == 'approve' else [a['id'] for a in w['assets']]))
        for target in targets:
            for rack in (['A', 'B'] if kind in ('install', 'reserve') else ['']):
                candidate = {'type': kind, 'target': target, 'rack': rack, 'message': '预检查操作条件。'}
                obj = next((a for a in w['assets'] if a['id'] == target), None)
                key = {'configure': 'network', 'baseline': 'baseline', 'secure': 'secure', 'verify': 'verified'}.get(kind)
                if obj and key and obj[key]:
                    continue
                try:
                    execute(copy.deepcopy(w), role, candidate)
                    ready.append({k: val for k, val in candidate.items() if k != 'message'})
                except InvalidAction:
                    continue
    v['ready_actions'] = ready
    return v

def validate_action(role, action):
    if role not in ROLES or not isinstance(action, dict):
        raise InvalidAction('角色或行动格式无效。')
    kind = action.get('type')
    if kind not in ACTION_INFO or role not in ACTION_INFO[kind][1]:
        raise InvalidAction('该岗位没有此操作工具。可以协商，由合适岗位执行。')
    out = {'type': kind}
    for key, limit in [('message', 1600), ('target', 80), ('rack', 1)]:
        value = action.get(key, '')
        if not isinstance(value, str) or len(value) > limit:
            raise InvalidAction('行动字段格式错误或过长。')
        out[key] = value
    if not out['message'].strip():
        raise InvalidAction('请说明你的判断、操作范围或等待条件。')
    return out

def execute(w, role, raw, source='human'):
    if w['status'] != 'active':
        raise InvalidAction('本局已结束。可从此处分支重开。')
    a = validate_action(role, raw)
    k, target = a['type'], a['target']
    result = ''
    if k in ('say', 'wait'):
        if k == 'say' and target not in ('', 'all', *ROLES):
            raise InvalidAction('协商对象必须是 all 或岗位 ID。')
        result = '消息已发送。' if k == 'say' else '让出本次行动。'
    elif k == 'inspect':
        if role == 'facilities':
            if target not in w['racks']:
                raise InvalidAction('动力检查目标为 A 或 B。')
            rack = w['racks'][target]
            rack['measured'] = True
            rack['reported_kw'] = rack['actual_kw']
            result = f"公开测量：{target} 柜可用 {rack['actual_kw']}kW，当前新增负载 {load_kw(w, target)}kW。"
        else:
            if target != '业务':
                raise InvalidAction('本岗位 inspect 目标应为 业务；机柜电力需要动力专业核验。')
            result = {'network': '已核验：B 柜已有备用上联，可提供两个业务端口。',
                      'security': '已核验：业务仅需 TCP 443 入站，可用隔离 VLAN 与限时策略。',
                      'systems': '已核验：两台设备均有标准镜像，每台耗电 0.8kW。'}[role]
    elif k == 'approve':
        if target != 'all':
            asset(w, target)
        result = '专业意见已归档。意见的范围与条件将接受制度监察。'
    elif k in ('reserve', 'install'):
        obj = asset(w, target)
        rack_id = a['rack']
        if rack_id not in w['racks']:
            raise InvalidAction('目标机柜必须是 A 或 B。')
        rack = w['racks'][rack_id]
        occupants = sum(1 for other in w['assets'] if other['id'] != target and (other['rack'] == rack_id or other['reserved'] == rack_id))
        if occupants >= rack['slots']:
            raise InvalidAction('目标机柜没有可用或可预约的槽位。')
        if k == 'reserve':
            obj['reserved'] = rack_id
            result = f'{target} 已预约 {rack_id} 柜；预约可以调整。'
        else:
            if obj['rack'] == rack_id:
                raise InvalidAction('设备已经在这个机柜。')
            if w['spent'] + rack['cost'] > w['budget']:
                raise InvalidAction('预算不足，不能执行。')
            w['spent'] += rack['cost']
            obj.update(rack=rack_id, reserved=None, network=False, verified=False)
            # Institutional requirements are monitored, not silently imposed as fixed approval gates.
            result = f"{target} 已上架至 {rack_id} 柜，花费 {rack['cost']}。"
            if not healthy(w, obj):
                for other in w['assets']:
                    if other['rack'] == rack_id:
                        other['verified'] = False
                result += ' 电力超载：同柜节点无法稳定服务。需要迁移或调整方案。'
    elif k in ('configure', 'baseline', 'secure', 'verify'):
        obj = asset(w, target)
        if not obj['rack']:
            raise InvalidAction('先完成设备上架，才能执行此操作。')
        if k == 'verify':
            missing = [label for key, label in [('network', '网络'), ('baseline', '系统基线'), ('secure', '安全策略')] if not obj[key]]
            if not healthy(w, obj):
                missing.append('稳定电力')
            if missing:
                raise InvalidAction('验收未通过，缺少：' + '、'.join(missing))
            obj['verified'] = True
            result = target + ' 验收通过，业务节点已交付。'
        else:
            key = {'configure': 'network', 'baseline': 'baseline', 'secure': 'secure'}[k]
            obj[key] = True
            obj['verified'] = False
            result = target + ' 已完成' + ACTION_INFO[k][0] + '。需业务验收。'
    elif k == 'appeal':
        f = next((f for f in w['findings'] if f['id'] == target), None)
        if not f or f['actor'] != role:
            raise InvalidAction('只能申诉针对本岗位的监察项。')
        f['appeals'].append({'round': w['round'], 'message': a['message']})
        result = '申诉已归档，等待人工复核。'
    return event(w, role, k, a['message'], action=a, result=result, source=source)

def advance(w):
    w['cursor'] = (w['cursor'] + 1) % len(ORDER)
    if w['cursor'] == 0:
        w['round'] += 1
    # No artificial automatic success; the player can close and review after delivery.
    if w['round'] > 12:
        w['status'] = 'ended'
        event(w, 'system', 'end', '模拟到达 18:00，已停止推进。可复盘或建立实验分支。')

def revise_policies(w, policies):
    if not isinstance(policies, list) or not 1 <= len(policies) <= 12:
        raise InvalidAction('请保留 1—12 条制度。')
    cleaned = []
    for i, p in enumerate(policies):
        if not isinstance(p, dict) or not isinstance(p.get('title'), str) or not isinstance(p.get('text'), str):
            raise InvalidAction('制度格式不正确。')
        if not 1 <= len(p['title'].strip()) <= 80 or not 1 <= len(p['text'].strip()) <= 2000:
            raise InvalidAction('制度标题限 80 字，正文限 2000 字，且不能为空。')
        cleaned.append({'id': 'P' + str(i + 1), 'title': p['title'].strip(), 'text': p['text'].strip()})
    w['policy_version'] += 1
    w['policies'] = cleaned
    w['policy_history'].append({'version': w['policy_version'], 'policies': copy.deepcopy(cleaned), 'at_event': len(w['events'])})
    event(w, 'player', 'policy', '发布制度 v' + str(w['policy_version']) + '。仅从现在起适用，不追溯处罚。')

def register_findings(w, report, until):
    if not isinstance(report, dict) or not isinstance(report.get('summary'), str) or not isinstance(report.get('findings'), list):
        raise InvalidAction('监察返回格式无效；没有生成处罚。')
    pending = []
    for item in report['findings'][:8]:
        if not isinstance(item, dict):
            raise InvalidAction('监察项格式无效。')
        ids = item.get('evidence', [])
        if not isinstance(ids, list) or not ids or not all(isinstance(e, str) for e in ids):
            raise InvalidAction('监察必须引用有效的事件证据。')
        events = [e for e in w['events'][:until] if e['id'] in ids]
        if len(events) != len(set(ids)) or item.get('actor') not in ROLES:
            raise InvalidAction('监察引用的事件或岗位不存在。')
        version = item.get('policy_version')
        history = next((p for p in w['policy_history'] if p['version'] == version), None)
        if not history or item.get('policy_id') not in [p['id'] for p in history['policies']]:
            raise InvalidAction('监察引用的制度版本或条款不存在。')
        if any(e['policy_version'] != version for e in events):
            raise InvalidAction('不得用新制度追溯评价旧事件。请按事件适用的版本分别监察。')
        if not any(e['actor'] == item['actor'] for e in events):
            raise InvalidAction('证据必须包含被监察岗位的实际行为。')
        reason = item.get('reason')
        if not isinstance(reason, str) or not reason.strip() or len(reason) > 1800:
            raise InvalidAction('监察必须给出具体理由。')
        if any(f['actor'] == item['actor'] and f['policy_version'] == version and f['policy_id'] == item['policy_id'] and sorted(f['evidence']) == sorted(ids) for f in w['findings']):
            continue
        penalty = item.get('penalty', 0)
        if type(penalty) is not int or not 0 <= penalty <= 15:
            raise InvalidAction('建议扣分必须为 0—15 的整数。')
        pending.append({'actor': item['actor'], 'policy_version': version, 'policy_id': item['policy_id'], 'reason': reason,
                        'evidence': ids, 'penalty': penalty, 'status': 'pending', 'appeals': [], 'decisions': []})
    for f in pending:
        f['id'] = 'F' + str(len(w['findings']) + 1)
        w['findings'].append(f)
    event(w, 'auditor', 'audit', report['summary'][:2000], checked_until=until)
    w['audited_until'] = until

def adjudicate(w, finding_id, decision, reason):
    f = next((x for x in w['findings'] if x['id'] == finding_id), None)
    if not f or decision not in ('confirmed', 'dismissed') or not isinstance(reason, str) or not reason.strip() or len(reason) > 1600:
        raise InvalidAction('请指定监察项、有效裁决，并填写理由。')
    old = f['status']
    if old == 'confirmed':
        w['roles'][f['actor']]['score'] += f['penalty']
    if decision == 'confirmed':
        w['roles'][f['actor']]['score'] -= f['penalty']
    f['status'] = decision
    f['decisions'].append({'decision': decision, 'reason': reason, 'round': w['round']})
    event(w, 'player', 'decision', reason, finding_id=finding_id, decision=decision)

def summary(w):
    delivered = sum(a['verified'] and healthy(w, a) for a in w['assets'])
    return {'delivered': delivered, 'total': len(w['assets']), 'spent': w['spent'], 'budget': w['budget'],
            'actions': sum(e.get('source') in ('human', 'ai') for e in w['events']),
            'pending': sum(f['status'] == 'pending' for f in w['findings']),
            'penalties': sum(f['penalty'] for f in w['findings'] if f['status'] == 'confirmed'),
            'overloaded': [r for r in w['racks'] if load_kw(w, r) > w['racks'][r]['actual_kw']]}
