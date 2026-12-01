#!/usr/bin/env python3
"""敲敲云应用首页「加入/创建组织」及加入申请审批。

只从命令行读连接信息，只从 JSON 读业务参数；禁止在本文件写死 api-base / token / 组织。
组织名、门牌号、申请人都在运行时现查解析，查不到 / 重名直接报错列出候选，不猜。

用法:
  python lowapp_org.py --api-base <URL> --token <TOKEN> --json '{"action":"list"}'
  python lowapp_org.py --api-base <URL> --token <TOKEN> --config <utf8.json>
  python lowapp_org.py --api-base <URL> --token <TOKEN> --password <用户给的登录密码> --json '{"action":"cancel","org":"组织名"}'

action 见 references/lowapp-org.md。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

try:
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stderr.reconfigure(encoding='utf-8')
except Exception:
    pass

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import desform_utils  # noqa: E402
from desform_utils import api_request  # noqa: E402

P = '/sys/tenant'

# 创建组织表单的下拉选项（与前端 AppTenant.vue 写死的取值一致）
TRADE = ['信息传输、软件和信息技术服务业', '制造业', '租赁和商务服务业', '教育', '金融业', '建筑业',
         '科学研究和技术服务业', '批发和零售业', '住宿和餐饮业', '电子商务', '线下零售与服务业',
         '文化、体育和娱乐业', '房地产业', '交通运输、仓储和邮政业', '卫生和社会工作',
         '公共管理、社会保障和社会组织', '电力、热力、燃气及水生产和供应业', '水利、环境和公共设施管理业',
         '居民服务、修理和其他服务业', '政府机构', '农、林、牧、渔业', '采矿业', '国际组织', '其他']
COMPANY_SIZE = ['20人以下', '21-99人', '100-499人', '500-999人', '1000-9999人', '10000人以上']
POSITION = ['总裁/总经理/CEO', '副总裁/副总经理/VP', '总监/主管/经理', '员工/专员/执行', '其他']
DEPARTMENT = ['总经办', '技术/IT/研发', '产品/设计', '销售/市场/运营', '人事/财务/行政', '资源/仓储/采购', '其他']
STATUS_TEXT = {'1': '正常', '3': '审核中', '4': '已拒绝'}


# 带 @SignatureValidation 的接口（如 invitationUser）要 X-Sign + X-TIMESTAMP；密钥为 JeecgBoot 默认 signatureSecret
SIGNATURE_SECRET = 'dd05f1c54d63749eda95f9fa6d49v442a'


def sign_of(params):
    # 与前端 signMd5Utils 一致：参数按 key 排序转 JSON，拼密钥后 MD5 大写；时间戳只放请求头不参与计算
    s = json.dumps(dict(sorted((k, str(v)) for k, v in (params or {}).items())), ensure_ascii=False, separators=(',', ':'))
    return hashlib.md5((s + SIGNATURE_SECRET).encode('utf-8')).hexdigest().upper()


def signed_request(path, method='POST', params=None):
    url = f'{desform_utils._API_BASE}{path}' + (f'?{urllib.parse.urlencode(params)}' if params else '')
    headers = desform_utils.get_headers()
    headers.pop('X-Timestamp', None)
    headers.update({'X-Sign': sign_of(params), 'X-TIMESTAMP': str(int(time.time() * 1000))})
    req = urllib.request.Request(url, data=b'' if method == 'POST' else None, headers=headers, method=method)
    return json.loads(desform_utils._urlopen(req).read().decode('utf-8'))


def call(path, data=None, method='GET', params=None, tenant_id='0', sign=False):
    # 账号级接口（列组织 / 创建 / 加入）发 X-Tenant-Id: 0；desform_utils 默认的 1 不是本账号组织时会 401
    desform_utils._TENANT_ID = str(tenant_id)
    try:
        r = signed_request(path, method=method, params=params) if sign else api_request(path, data=data, method=method, params=params)
    except urllib.error.HTTPError as e:  # 带出后端原因（如「Token失效，请重新登录!」）
        try:
            msg = json.loads(e.read().decode('utf-8')).get('message')
        except Exception:
            msg = None
        raise RuntimeError(f'{method} {path} HTTP {e.code}: {msg or e.reason}') from None
    if not r.get('success'):
        raise RuntimeError(f'{method} {path} 失败: {r.get("message")}')
    return r


def opt(word, options, what):
    """下拉项：写中文或序号（1 起）均可，返回前端提交的 value（序号字符串）。"""
    if word is None:
        return None
    w = str(word)
    if w.isdigit() and 1 <= int(w) <= len(options):
        return w
    if w in options:
        return str(options.index(w) + 1)
    raise ValueError(f'{what}「{word}」不存在，可选: {options}')


def my_orgs():
    res = call(f'{P}/getCurrentUserTenant').get('result') or {}
    return [{'id': t.get('id'), 'name': t.get('name')} for t in res.get('list') or []]


def find_org(word):
    orgs = my_orgs()
    w = str(word)
    c = [o for o in orgs if str(o['id']) == w] or [o for o in orgs if o['name'] == w]
    if len(c) == 1:
        return c[0]
    if not c:
        raise ValueError(f'当前账号不在组织「{word}」里，所在组织: {[o["name"] for o in orgs]}')
    raise ValueError(f'组织「{word}」重名，请改用 id: {c}')


def org_info(org):
    r = call(f'{P}/queryTenantAuthInfo', params={'id': org['id']}, tenant_id=org['id']).get('result') or {}
    t = r.get('sysTenant') or {}
    return {'id': t.get('id'), 'name': t.get('name'), 'houseNumber': t.get('houseNumber'),
            'createBy': t.get('createBy')}


def pending(org):
    res = call(f'{P}/getUserTenantPageList', tenant_id=org['id'],
               params={'userTenantStatus': '3,4', 'type': 'createBy', 'pageNo': 1, 'pageSize': 500}).get('result') or {}
    return [{'userId': u.get('id'), 'username': u.get('username'), 'realname': u.get('realname'),
             'phone': u.get('phone'), 'status': STATUS_TEXT.get(str(u.get('status')), u.get('status'))}
            for u in res.get('records') or []]


def pick_applicants(org, words):
    pool = pending(org)
    hit = []
    for w in words:
        c = [u for u in pool if w in (u['userId'], u['username'], u['realname'], u['phone'])]
        if len(c) != 1:
            raise ValueError(f'待审申请里{"没有" if not c else "有多个"}「{w}」，现有: '
                             f'{[(u["username"], u["realname"], u["status"]) for u in pool]}')
        hit.append(c[0])
    return hit


def run(cfg, password=None, secret=None):
    a = cfg.get('action')
    if a == 'list':
        return my_orgs()
    if a == 'info':
        return org_info(find_org(cfg['org']))
    if a == 'create':
        name = (cfg.get('name') or '').strip()
        if not name:
            raise ValueError('JSON 必须提供 name（组织名称）')
        same = [o for o in my_orgs() if o['name'] == name]
        if same and not cfg.get('allowDuplicate'):
            raise ValueError(f'当前账号已在同名组织里: {same}；确需再建同名组织请加 "allowDuplicate": true')
        body = {'name': name, 'status': '1'}
        for k, opts, what in (('trade', TRADE, '行业'), ('companySize', COMPANY_SIZE, '规模'),
                              ('position', POSITION, '您的职级'), ('department', DEPARTMENT, '您的部门')):
            v = opt(cfg.get(k), opts, what)
            if v:
                body[k] = v
        # 会员额度按「请求头 X-Tenant-Id 所指、本账号自建且开了会员的组织」判（PayInterceptor.izExistTenantCountVip），
        # 头为 0 时恒按默认额度 → 先照旧用 0，报上限再依次换本账号自建的组织当请求头重试；viaOrg 可显式指定
        if cfg.get('viaOrg'):
            heads = [str(find_org(cfg['viaOrg'])['id'])]
        else:
            me = token_username()
            mine = call(f'{P}/getCurrentUserTenant').get('result') or {}
            heads = ['0'] + [str(t['id']) for t in mine.get('list') or [] if me and t.get('createBy') == me]
        err = None
        for h in heads:
            try:
                r = call(f'{P}/saveTenantJoinUser', data=body, method='POST', tenant_id=h)
                break
            except RuntimeError as e:
                if '已达上限' not in str(e):
                    raise
                err = e
        else:
            raise RuntimeError(f'{err}（已依次用请求头租户 {heads} 试过：本账号自建的组织都没开会员，或会员额度也已用满；'
                               f'需升级会员或换账号）')
        new = [o for o in my_orgs() if o['name'] == name and o['id'] not in [s['id'] for s in same]]
        if not new:
            raise RuntimeError(f'接口返回成功（{r.get("message")}），但回读当前账号的组织列表里没有「{name}」')
        return {'created': org_info(new[0]), 'message': r.get('message')}
    if a == 'join':
        hn = (cfg.get('houseNumber') or '').strip()
        if not hn:
            raise ValueError('JSON 必须提供 houseNumber（组织门牌号，向该组织管理员获取）')
        r = call(f'{P}/joinTenantByHouseNumber', data={'houseNumber': hn}, method='POST')
        return {'message': r.get('message'), 'note': '已提交申请，需该组织管理员审批（pending → approve）后才算加入'}
    if a == 'pending':
        return pending(find_org(cfg['org']))
    if a in ('invites', 'accept_invite', 'refuse_invite'):
        # 对应「我的组织」页（MyVipTenant.vue）：userTenantStatus=5 为待接受的邀请；加入 status=1，拒绝 status=4
        desform_utils._TENANT_ID = '0'
        rows = (call('/sys/tenant/getTenantListByUserId', params={'userTenantStatus': '5'}).get('result') or [])
        invites = [{'id': str(t.get('tenantUserId')), 'name': t.get('name'), 'createBy': t.get('createBy'),
                    'houseNumber': t.get('houseNumber')} for t in rows if str(t.get('userTenantStatus')) == '5']
        if a == 'invites':
            return invites
        w = str(cfg.get('org') or '')
        hit = [i for i in invites if w in (i['id'], i['name'])]
        if len(hit) != 1:
            raise ValueError(f'待接受的邀请里{"没有" if not hit else "有多个"}「{w}」，现有: {invites}')
        r = call('/sys/tenant/agreeOrRefuseJoinTenant', method='PUT', sign=True,
                 params={'tenantId': hit[0]['id'], 'status': '1' if a == 'accept_invite' else '4'})
        return {'invite': hit[0], 'message': r.get('message'), 'orgsNow': my_orgs()}
    if a in ('approve', 'reject'):
        org = find_org(cfg['org'])
        users = cfg.get('users') or []
        if not users:
            raise ValueError('JSON 必须提供 users（申请人 username / 姓名 / 手机号 / userId）')
        status = '1' if a == 'approve' else '4'
        done = []
        for u in pick_applicants(org, users):
            call(f'{P}/agreeOrRejectUserJoin', method='PUT', params={'userId': u['userId'], 'status': status},
                 tenant_id=org['id'])
            done.append(u['realname'] or u['username'])
        left = {u['userId']: u['status'] for u in pending(org)}
        return {'org': org['name'], a: done, 'pendingNow': left}
    if a == 'cancel':
        org = find_org(cfg['org'])
        if not password:
            raise ValueError(f'注销组织「{org["name"]}」需要当前账号的登录密码：请向用户询问后用 --password 传入'
                             '（不要写进 JSON / 文件，不要猜）')
        # 后端签名 cancelTenant(@RequestBody SysTenant, request)：必须有 JSON 体，密码从 URL 参数取
        r = call(f'{P}/cancelTenant', method='PUT', data={'id': org['id']},
                 params={'id': org['id'], 'loginPassword': password}, tenant_id=org['id'])
        if any(o['id'] == org['id'] for o in my_orgs()):
            raise RuntimeError(f'接口返回成功（{r.get("message")}），但回读组织列表里「{org["name"]}」仍在')
        return {'cancelled': org['name'], 'id': org['id'], 'message': r.get('message'),
                'remaining': [o['name'] for o in my_orgs()]}
    if a.startswith('role_'):
        return run_role(a, cfg, find_org(cfg['org']))
    if a.startswith('admin_'):
        return run_admin(a, cfg, find_org(cfg['org']))
    if a.startswith('depart_'):
        return run_depart(a, cfg, find_org(cfg['org']))
    if a == 'update':
        return update_org(cfg, find_org(cfg['org']))
    if a.startswith('app_'):
        return run_app(a, cfg, find_org(cfg['org']))
    if a.startswith('third_'):
        return run_third(a, cfg, find_org(cfg['org']), secret)
    if a.startswith('position_'):
        return run_position(a, cfg, find_org(cfg['org']))
    if a in ('member_list', 'member_add', 'member_invite', 'member_set_departs', 'member_delete'):
        return run_member(a, cfg, find_org(cfg['org']), password)
    raise ValueError(f'未知 action: {a}')


# ---------------------------------------------------------------- 组织信息（组织管理 → 组织信息）

def tenant_raw(org):
    r = call(f'{P}/queryTenantAuthInfo', params={'id': org['id']}, tenant_id=org['id']).get('result') or {}
    return r.get('sysTenant') or {}


def trade_options():
    """系统字典 trade（组织信息页「所在行业」下拉）；getDictItems 要真签名，用 queryAllDictItems 取。"""
    items = (call('/sys/dict/queryAllDictItems').get('result') or {}).get('trade') or []
    return [(str(i.get('value')), i.get('text') or i.get('label')) for i in items]


def upload_logo(org, path):
    import mimetypes
    import urllib.request
    import uuid
    if not os.path.isfile(path):
        raise ValueError(f'LOGO 文件不存在: {path}')
    boundary = uuid.uuid4().hex
    name = os.path.basename(path)
    ctype = mimetypes.guess_type(name)[0] or 'application/octet-stream'
    body = (f'--{boundary}\r\nContent-Disposition: form-data; name="biz"\r\n\r\nlogo\r\n'
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n'
            f'Content-Type: {ctype}\r\n\r\n').encode('utf-8') + open(path, 'rb').read() + f'\r\n--{boundary}--\r\n'.encode()
    desform_utils._TENANT_ID = str(org['id'])
    h = desform_utils.get_headers()
    h['Content-Type'] = f'multipart/form-data; boundary={boundary}'
    req = urllib.request.Request(f'{desform_utils.get_api_base()}/sys/common/upload', data=body, headers=h, method='POST')
    r = json.loads(desform_utils._urlopen(req).read().decode('utf-8'))
    if not r.get('success') or not r.get('message'):
        raise RuntimeError(f'LOGO 上传失败: {r.get("message")}')
    return r['message']  # 上传接口把文件路径放在 message 里


def update_org(cfg, org):
    """界面每项单独保存（PUT editOwnTenant {id, 字段}），这里也逐项提交。"""
    changes = {}
    if 'name' in cfg:
        if not str(cfg['name']).strip():
            raise ValueError('组织名称不能为空')
        changes['name'] = str(cfg['name']).strip()
    if 'trade' in cfg:
        changes['trade'] = _pick_opt(cfg['trade'], trade_options(), '所在行业') if cfg['trade'] else ''
    if 'companyAddress' in cfg:
        code = str(cfg['companyAddress'] or '')
        if code and not (code.isdigit() and len(code) == 6):
            raise ValueError('所在地写 6 位行政区划代码（区县级，如 110105）；清空写 ""')
        changes['companyAddress'] = code
    if 'workPlace' in cfg:
        changes['workPlace'] = str(cfg['workPlace'] or '')
    if 'logo' in cfg:  # 本地图片路径；"" = 清除 LOGO
        changes['companyLogo'] = upload_logo(org, cfg['logo']) if cfg['logo'] else ''
    if not changes:
        raise ValueError('至少给出 name / trade / companyAddress / workPlace / logo 之一')
    for k, v in changes.items():
        call(f'{P}/editOwnTenant', method='PUT', tenant_id=org['id'], data={'id': org['id'], k: v})
    t = tenant_raw(org)
    bad = {k: t.get(k) for k, v in changes.items() if str(t.get(k) or '') != str(v)}
    if bad:
        raise RuntimeError(f'保存后回读不一致: {bad}')
    trades = dict(trade_options())
    return {'id': t.get('id'), 'name': t.get('name'), 'trade': trades.get(str(t.get('trade')), t.get('trade')),
            'companyAddress': t.get('companyAddress'), 'workPlace': t.get('workPlace'), 'companyLogo': t.get('companyLogo')}


def _pick_opt(word, options, what):
    w = str(word)
    for v, t in options:
        if w in (v, t):
            return v
    raise ValueError(f'{what}「{word}」不存在，可选: {[t for _, t in options]}')


# ---------------------------------------------------------------- 第三方配置（组织管理 → 第三方配置）

THIRD_TYPES = {'dingtalk': '钉钉', 'wechat_enterprise': '企业微信', 'feishu': '飞书'}


def third_type(word):
    w = str(word or '')
    for code, name in THIRD_TYPES.items():
        if w in (code, name, name + '集成'):
            return code
    raise ValueError(f'集成类型「{word}」不存在，可选: {list(THIRD_TYPES.values())}')


def mask(v):
    v = str(v or '')
    return '' if not v else ('*' * max(len(v) - 4, 4) + v[-4:] if len(v) > 4 else '****')


def third_conf(org, t):
    return call('/sys/thirdApp/getThirdConfigByTenantId', tenant_id=org['id'],
                params={'tenantId': org['id'], 'thirdType': t}).get('result')


def third_view(c, t):
    if not c:
        return {'type': THIRD_TYPES[t], 'bound': False}
    out = {'type': THIRD_TYPES[t], 'bound': True, 'enabled': c.get('status') in (1, '1'),
           'appKey': mask(c.get('clientId')), 'appSecret': mask(c.get('clientSecret'))}
    if t == 'dingtalk':
        out['corpId'] = mask(c.get('corpId'))
    if t != 'feishu':
        out['agentId'] = mask(c.get('agentId'))
    return out


def run_third(a, cfg, org, secret=None):
    t = third_type(cfg.get('type'))
    c = third_conf(org, t)
    if a == 'third_get':
        return third_view(c, t)  # 只给脱敏值，不回显密钥
    if a == 'third_save':
        body = dict(c or {})
        body.update({'tenantId': org['id'], 'thirdType': t})
        for k, src in (('corpId', 'corpId'), ('agentId', 'agentId'), ('clientId', 'appKey')):
            if cfg.get(src) not in (None, ''):
                body[k] = str(cfg[src])
        if 'enabled' in cfg:
            body['status'] = 1 if cfg['enabled'] else 0
        body.setdefault('status', 1)
        if secret:
            body['clientSecret'] = secret
        need = ['clientId', 'clientSecret'] + (['corpId'] if t == 'dingtalk' else []) + (['agentId'] if t != 'feishu' else [])
        miss = [k for k in need if not body.get(k)]
        if miss:
            names = {'clientId': 'appKey', 'clientSecret': 'AppSecret（用 --secret 传）', 'corpId': 'corpId', 'agentId': 'agentId'}
            raise ValueError(f'{THIRD_TYPES[t]}集成缺少: {[names[k] for k in miss]}；向用户要，不要猜')
        if t == 'feishu':
            body.pop('agentId', None)
        if t != 'dingtalk':
            body.pop('corpId', None)
        url = '/sys/thirdApp/editThirdAppConfig' if body.get('id') else '/sys/thirdApp/addThirdAppConfig'
        call(url, method='POST', tenant_id=org['id'], data=body)
        return third_view(third_conf(org, t), t)
    if a == 'third_unbind':
        if not c:
            raise ValueError(f'组织「{org["name"]}」没有绑定{THIRD_TYPES[t]}')
        call('/sys/thirdApp/deleteThirdAppConfig', method='DELETE', tenant_id=org['id'], params={'id': c['id']})
        return third_view(third_conf(org, t), t)
    if a == 'third_sync':
        if t == 'wechat_enterprise':
            raise ValueError('企业微信同步要在界面里逐个把企业微信用户对应到本地用户，不支持一条命令同步')
        if not c:
            raise ValueError(f'组织「{org["name"]}」没有绑定{THIRD_TYPES[t]}，先 third_save')
        path = {'dingtalk': 'dingtalk', 'feishu': 'feishu'}[t]
        desform_utils._TENANT_ID = str(org['id'])
        r = api_request(f'/sys/thirdApp/sync/{path}/departAndUser/toLocal', method='GET')
        res = r.get('result') or {}
        return {'success': r.get('success'), 'message': r.get('message'),
                'successInfo': res.get('successInfo'), 'failInfo': res.get('failInfo')}
    raise ValueError(f'未知 action: {a}')


# ---------------------------------------------------------------- 应用管理（组织管理 → 应用管理）

def org_apps(org, keyword=None, open_status=None):
    params = {'tenantId': org['id']}
    if keyword:
        params['searchKeyWord'] = keyword
    if open_status is not None:
        params['openStatus'] = open_status
    rs = call('/online/lowApp/tenantAppList', tenant_id=org['id'], params=params).get('result') or []
    return [{'id': x.get('id'), 'appName': x.get('appName'), 'formCount': x.get('formCount'),
             'open': x.get('openStatus') in (1, '1'), 'owner': x.get('realname'),
             'ownerId': x.get('ownerId'), 'createTime': x.get('createTime')} for x in rs]


def find_app(org, word):
    apps = org_apps(org)
    c = [x for x in apps if x['id'] == str(word)] or [x for x in apps if x['appName'] == word]
    if len(c) == 1:
        return c[0]
    if not c:
        raise ValueError(f'组织「{org["name"]}」没有应用「{word}」，现有: {[x["appName"] for x in apps]}')
    raise ValueError(f'应用「{word}」重名，请改用 id: {[(x["appName"], x["id"], x["createTime"]) for x in c]}')


def run_app(a, cfg, org):
    if a == 'app_list':
        st = cfg.get('status')
        st = {'开启': 1, 'open': 1, '关闭': 0, 'close': 0}.get(st, st)
        return org_apps(org, cfg.get('keyword'), st)
    app = find_app(org, cfg['app'])
    if a in ('app_open', 'app_close'):
        # 关闭：所有人不能再使用和查看，应用下工作流全部停用；重新开启后工作流要在应用里手动开启
        call('/online/lowApp/edit', method='PUT', tenant_id=org['id'],
             data={'id': app['id'], 'openStatus': 1 if a == 'app_open' else 0})
        now = find_app(org, app['id'])
        if now['open'] != (a == 'app_open'):
            raise RuntimeError('保存后回读状态不一致')
        return dict(now, note='应用下的工作流不会自动重新开启，需要在应用里手动开启' if a == 'app_open' else
                    '应用已关闭，应用下工作流已全部停用')
    if a == 'app_manage':
        r = call('/online/lowAppAuth/doManage', method='PUT', tenant_id=org['id'],
                 data={'id': app['id'], 'tenantId': org['id']})
        return {'app': app['appName'], 'message': r.get('message')}
    if a == 'app_transfer':
        to = org_users(org, [cfg['owner']])[0]
        if to == app['ownerId']:
            raise ValueError('新拥有者就是当前拥有者')
        call('/online/lowApp/changeOwner', method='PUT', tenant_id=org['id'], data={'id': app['id'], 'ownerId': to})
        now = find_app(org, app['id'])
        if now['ownerId'] != to:
            raise RuntimeError('转交后回读拥有者不一致')
        return now
    raise ValueError(f'未知 action: {a}')


# ---------------------------------------------------------------- 职位（组织信息 → 职位「设置」）

def positions(org):
    r = call('/sys/position/list', tenant_id=org['id'], params={'pageNo': 1, 'pageSize': 1000})
    return [{'id': p.get('id'), 'name': p.get('name'), 'code': p.get('code')} for p in (r.get('result') or {}).get('records') or []]


def find_position(org, word):
    ps = positions(org)
    c = [p for p in ps if str(word) in (p['id'], p['code'])] or [p for p in ps if p['name'] == word]
    if len(c) == 1:
        return c[0]
    if not c:
        raise ValueError(f'组织「{org["name"]}」没有职位「{word}」，现有: {[p["name"] for p in ps]}')
    raise ValueError(f'职位「{word}」重名，请改用 id: {c}')


def position_members(org, p):
    r = call('/sys/position/getPositionUserList', tenant_id=org['id'], params={'positionId': p['id'], 'pageNo': 1, 'pageSize': 999})
    res = r.get('result')
    recs = res.get('records') if isinstance(res, dict) else res
    return [{'userId': u.get('id'), 'realname': u.get('realname'), 'username': u.get('username')} for u in recs or []]


def run_position(a, cfg, org):
    if a == 'position_list':
        return [dict(p, members=len(position_members(org, p))) for p in positions(org)]
    if a == 'position_create':
        name = (cfg.get('name') or '').strip()
        if not name:
            raise ValueError('JSON 必须提供 name（职位名称）')
        if any(p['name'] == name for p in positions(org)):
            raise ValueError(f'已有职位「{name}」')
        call('/sys/position/add', method='POST', tenant_id=org['id'], data={'name': name}, params={'name': name})
        return find_position(org, name)
    p = find_position(org, cfg['position'])
    if a == 'position_update':
        name = (cfg.get('name') or '').strip()
        if not name:
            raise ValueError('JSON 必须提供 name（新职位名称）')
        body = {'id': p['id'], 'name': name}
        call('/sys/position/edit', method='POST', tenant_id=org['id'], data=body, params=body)
        return find_position(org, p['id'])
    if a == 'position_delete':
        ms = position_members(org, p)
        if ms and not cfg.get('force'):
            raise ValueError(f'职位「{p["name"]}」下还有成员 {[m["realname"] for m in ms]}；先移出，或确认后加 "force": true')
        call('/sys/position/delete', method='DELETE', tenant_id=org['id'], params={'id': p['id']})
        if any(x['id'] == p['id'] for x in positions(org)):
            raise RuntimeError('删除后回读仍存在')
        return {'deleted': p['name'], 'remaining': [x['name'] for x in positions(org)]}
    if a == 'position_members':
        return position_members(org, p)
    if a in ('position_add_members', 'position_remove_members'):
        users = cfg.get('users') or []
        if not users:
            raise ValueError('JSON 必须提供 users')
        if a == 'position_add_members':
            ids = org_users(org, users)
            q = {'userIds': ','.join(ids), 'positionId': p['id']}
            call('/sys/position/savePositionUser', method='POST', tenant_id=org['id'], params=q,
                 data={'userIds': ids, 'positionId': p['id']})
        else:
            cur = position_members(org, p)
            ids = []
            for w in users:
                c = [m for m in cur if w in (m['userId'], m['username'], m['realname'])]
                if not c:
                    raise ValueError(f'「{w}」不在职位「{p["name"]}」里')
                ids.append(c[0]['userId'])
            call('/sys/position/removePositionUser', method='DELETE', tenant_id=org['id'],
                 params={'userIds': ','.join(ids), 'positionId': p['id']})
        return {'position': p['name'], 'members': position_members(org, p)}
    raise ValueError(f'未知 action: {a}')


# ---------------------------------------------------------------- 部门（人员与部门 → 左侧部门树）

def departs(org):
    out = []

    def walk(nodes, path):
        for n in nodes or []:
            p = f'{path}/{n.get("departName")}' if path else n.get('departName')
            out.append({'id': n.get('id'), 'name': n.get('departName'), 'path': p, 'parentId': n.get('parentId') or ''})
            walk(n.get('children'), p)
    walk(call('/sys/sysDepart/queryTreeList', tenant_id=org['id']).get('result'), '')
    return out


def find_depart(org, word):
    """部门写名称、路径（研发部/前端组）或 id。"""
    ds = departs(org)
    w = str(word)
    c = [d for d in ds if w in (d['id'], d['path'])] or [d for d in ds if d['name'] == w]
    if len(c) == 1:
        return c[0]
    if not c:
        raise ValueError(f'组织「{org["name"]}」没有部门「{word}」，现有: {[d["path"] for d in ds]}')
    raise ValueError(f'部门「{word}」重名，请写完整路径: {[d["path"] for d in c]}')


def run_depart(a, cfg, org):
    if a == 'depart_list':
        return [{'path': d['path'], 'id': d['id']} for d in departs(org)]
    if a == 'depart_create':
        name = (cfg.get('name') or '').strip()
        if not name:
            raise ValueError('JSON 必须提供 name（部门名称）')
        parent = find_depart(org, cfg['parent']) if cfg.get('parent') else None
        if any(d['name'] == name and d['parentId'] == (parent['id'] if parent else '') for d in departs(org)):
            raise ValueError(f'同级已有部门「{name}」')
        call('/sys/sysDepart/add', method='POST', tenant_id=org['id'],
             data={'departName': name, 'parentId': parent['id'] if parent else ''})
        return find_depart(org, f'{parent["path"]}/{name}' if parent else name)
    d = find_depart(org, cfg['depart'])
    if a == 'depart_update':
        info = call('/sys/user/getUpdateDepartInfo', tenant_id=org['id'], params={'id': d['id']}).get('result') or {}
        charge = info.get('chargePersonList') or []
        if 'chargePersons' in cfg:
            # 界面下拉选项 = 该部门现有成员，value 是用户 id（不是 username）
            pool = call('/sys/sysDepart/getUsersByDepartTenantId', tenant_id=org['id'],
                        params={'departId': d['id']}).get('result') or []
            charge = []
            for w in cfg['chargePersons']:
                c = [u for u in pool if w in (u.get('id'), u.get('realname'), u.get('username'))]
                if not c:
                    c = [u for u in pool if u.get('id') in org_users(org, [w])]
                if not c:
                    raise ValueError(f'「{w}」不在部门「{d["path"]}」里，先 member_set_departs 把人分进该部门；'
                                     f'部门现有成员: {[u.get("realname") for u in pool]}')
                charge.append(c[0]['id'])
        body = {'departId': d['id'], 'departName': cfg.get('name') or info.get('departName'),
                'parentId': info.get('parentId') or '', 'hasSub': info.get('hasSub') or False,
                'chargePerson': charge, 'chargePersonList': charge}
        call('/sys/user/doUpdateDepartInfo', method='PUT', tenant_id=org['id'], data=body)
        after = call('/sys/user/getUpdateDepartInfo', tenant_id=org['id'], params={'id': d['id']}).get('result') or {}
        return {'depart': after.get('departName'), 'chargePersons': after.get('chargePersonList')}
    if a == 'depart_delete':
        call('/sys/sysDepart/delete', method='DELETE', tenant_id=org['id'], params={'id': d['id']})
        if any(x['id'] == d['id'] for x in departs(org)):
            raise RuntimeError('删除后回读仍存在')
        return {'deleted': d['path'], 'remaining': [x['path'] for x in departs(org)]}
    raise ValueError(f'未知 action: {a}')


# ---------------------------------------------------------------- 成员（人员与部门 → 添加成员 / 邀请成员）

def run_member(a, cfg, org, password=None):
    def members():
        res = call('/sys/user/list', tenant_id=org['id'], params={'pageNo': 1, 'pageSize': 1000})
        return [{'userId': u.get('id'), 'username': u.get('username'), 'realname': u.get('realname'),
                 'phone': u.get('phone'), 'departs': u.get('orgCodeTxt')} for u in (res.get('result') or {}).get('records') or []]
    if a == 'member_list':
        return members()
    dep_ids = [find_depart(org, x)['id'] for x in cfg.get('departs') or []]
    if a == 'member_invite':
        phone = str(cfg.get('phone') or '').strip()
        if not phone:
            raise ValueError('JSON 必须提供 phone（被邀请人已注册的手机号）')
        if len(dep_ids) > 1:
            raise ValueError('邀请时只能指定一个部门')
        q = {'phone': phone}
        if dep_ids:
            q['departId'] = dep_ids[0]
        # 该接口带签名校验，参数只走 URL 且全部参与签名（不签会报「Sign签名校验失败」）
        r = call(f'{P}/invitationUser', method='POST', tenant_id=org['id'], params=q, sign=True)
        return {'message': r.get('message'), 'members': [m['realname'] for m in members()]}
    if a == 'member_add':
        realname = (cfg.get('realname') or '').strip()
        phone, email = str(cfg.get('phone') or '').strip(), str(cfg.get('email') or '').strip()
        if not realname or not (phone or email):
            raise ValueError('JSON 必须提供 realname，以及 phone 或 email（作登录账号）')
        if not password:
            raise ValueError('添加成员会新建登录账号，需要初始密码：请向用户询问后用 --password 传入（8-20 位，含字母和数字）')
        login = 'phone' if phone else 'email'
        body = {'loginType': login, 'username': phone or email, 'realname': realname, 'password': password,
                'selecteddeparts': ','.join(dep_ids), 'post': cfg.get('post') or '', 'workAddress': ''}
        body[login] = phone or email
        call('/sys/user/add', method='POST', tenant_id=org['id'], data=body)
        hit = [m for m in members() if m['username'] == (phone or email)]
        if not hit:
            raise RuntimeError('接口返回成功，但回读组织成员里没有该账号')
        return hit[0]
    if a == 'member_set_departs':
        # 界面「批量编辑 → 部门」：只改部门这一项，**覆盖**为给定部门；不要用整条用户编辑接口
        ids = org_users(org, cfg.get('users') or [])
        if not ids:
            raise ValueError('JSON 必须提供 users')
        if 'departs' not in cfg:
            raise ValueError('JSON 必须提供 departs（部门名/路径列表）')
        if not dep_ids:
            raise ValueError('departs 不能为空：后端把空值当「不修改」，清不掉部门；要移出部门请改分到别的部门')
        call('/sys/user/batchEditUsers', method='PUT', tenant_id=org['id'],
             data={'userIds': json.dumps(ids), 'selecteddeparts': ','.join(dep_ids)})
        return [m for m in members() if m['userId'] in ids]
    if a == 'member_delete':
        if not password:
            raise ValueError('删除成员需要当前账号（组织创建人）的登录密码：请向用户询问后用 --password 传入')
        ids = org_users(org, cfg.get('users') or [])
        for i in ids:
            call(f'{P}/deleteUser', method='DELETE', tenant_id=org['id'], params={'id': i, 'password': password})
        return {'members': [m['realname'] for m in members()]}
    raise ValueError(f'未知 action: {a}')


# ---------------------------------------------------------------- 管理员（组织管理 → 管理员）

ADMIN_TYPES = {'superAdmin': '超级管理员', 'accountAdmin': '组织账户管理员', 'appAdmin': '组织应用管理员'}


def admin_type(word):
    w = str(word or '')
    for code, name in ADMIN_TYPES.items():
        if w in (code, name) or (w and w in name and len(w) >= 2 and w != '管理员'):
            return code
    raise ValueError(f'管理员类型「{word}」不存在，可选: {list(ADMIN_TYPES.values())}（或 {list(ADMIN_TYPES)}）')


def admin_pack(org, code):
    r = call(f'{P}/getTenantPackInfo', tenant_id=org['id'], params={'tenantId': org['id'], 'packCode': code}).get('result') or {}
    users = [{'userId': u.get('id'), 'username': u.get('username'), 'realname': u.get('realname')}
             for u in r.get('userList') or []]
    return {'packId': r.get('packId'), 'packName': r.get('packName'), 'users': users}


def token_username():
    """从 JWT 载荷取当前账号 username（只解码不验签）。"""
    import base64
    try:
        seg = desform_utils._TOKEN.split('.')[1]
        return json.loads(base64.urlsafe_b64decode(seg + '=' * (-len(seg) % 4))).get('username')
    except Exception:
        return None


def run_admin(a, cfg, org):
    if a == 'admin_list':
        return {ADMIN_TYPES[c]: [u['realname'] or u['username'] for u in admin_pack(org, c)['users']] for c in ADMIN_TYPES}
    code = admin_type(cfg.get('type'))
    pack = admin_pack(org, code)
    if not pack['packId']:
        raise RuntimeError(f'组织「{org["name"]}」查不到「{ADMIN_TYPES[code]}」的管理员包')
    users = cfg.get('users') or []
    if not users:
        raise ValueError('JSON 必须提供 users（username / 姓名 / 手机号 / userId）')
    base = {'packId': pack['packId'], 'packName': pack['packName'], 'tenantId': org['id']}
    if a == 'admin_add':
        ids = org_users(org, users)
        have = {u['userId'] for u in pack['users']}
        new = [i for i in ids if i not in have]
        if new:
            names = []
            for i in new:
                res = call('/sys/user/selectUserList', tenant_id=org['id'], params={'id': i, 'pageNo': 1, 'pageSize': 5})
                names += [u.get('realname') for u in (res.get('result') or {}).get('records') or [] if u.get('id') == i]
            call(f'{P}/addTenantPackUser', method='POST', tenant_id=org['id'],
                 data=dict(base, userId=','.join(new), realname=','.join(n or '' for n in names)))
    elif a == 'admin_remove':
        me = token_username()
        creator = org_info(org).get('createBy')
        for w in users:
            c = [u for u in pack['users'] if w in (u['userId'], u['username'], u['realname'])]
            if not c:
                raise ValueError(f'「{w}」不是「{ADMIN_TYPES[code]}」')
            u = c[0]
            if code == 'superAdmin' and u['username'] == creator:
                raise ValueError(f'「{u["realname"]}」是组织创建人，不能移出超级管理员（与界面一致）')
            if u['username'] == me and not cfg.get('confirmSelf'):
                raise ValueError('要移除的是当前账号自己，移除后将失去该权限；确需如此请加 "confirmSelf": true')
            call(f'{P}/deleteTenantPackUser', method='PUT', tenant_id=org['id'],
                 data=dict(base, userId=u['userId'], realname=u['realname']))
    else:
        raise ValueError(f'未知 action: {a}')
    return {'type': ADMIN_TYPES[code], 'users': [u['realname'] or u['username'] for u in admin_pack(org, code)['users']]}


# ---------------------------------------------------------------- 组织角色（组织管理 → 组织角色）

def org_roles(org):
    res = call('/sys/role/listByTenant', tenant_id=org['id'],
               params={'tenantId': org['id'], 'pageNo': 1, 'pageSize': 1000, 'column': 'createTime', 'order': 'desc'})
    return [{k: x.get(k) for k in ('id', 'roleName', 'roleCode', 'description')}
            for x in (res.get('result') or {}).get('records') or []]


def find_org_role(org, word):
    rs = org_roles(org)
    w = str(word)
    c = [r for r in rs if w in (r['id'], r['roleCode'])] or [r for r in rs if r['roleName'] == w]
    if len(c) == 1:
        return c[0]
    if not c:
        raise ValueError(f'组织「{org["name"]}」没有角色「{word}」，现有: {[r["roleName"] for r in rs]}')
    raise ValueError(f'角色「{word}」重名，请改用 id 或 roleCode: {c}')


def role_members(org, role):
    res = call('/sys/user/userRoleList', tenant_id=org['id'], params={'roleId': role['id'], 'pageNo': 1, 'pageSize': 1000})
    return [{'userId': u.get('id'), 'username': u.get('username'), 'realname': u.get('realname')}
            for u in (res.get('result') or {}).get('records') or []]


def org_users(org, words):
    """按 username / 姓名 / 手机号 / userId 在该组织成员里精确找人。"""
    ids = []
    for w in words:
        c = []
        for k in ('username', 'realname', 'phone'):
            res = call('/sys/user/selectUserList', tenant_id=org['id'], params={k: w, 'pageNo': 1, 'pageSize': 50})
            c = [u for u in (res.get('result') or {}).get('records') or [] if u.get(k) == w or u.get('id') == w]
            if c:
                break
        if len(c) != 1:
            raise ValueError(f'组织「{org["name"]}」里{"找不到" if not c else "有多个"}用户「{w}」'
                             + (f': {[(u.get("username"), u.get("realname")) for u in c]}' if c else ''))
        ids.append(c[0]['id'])
    return ids


def run_role(a, cfg, org):
    if a == 'role_list':
        return [dict(r, members=len(role_members(org, r))) for r in org_roles(org)]
    if a == 'role_create':
        name = (cfg.get('name') or '').strip()
        if not name:
            raise ValueError('JSON 必须提供 name（角色名称）')
        if any(r['roleName'] == name for r in org_roles(org)):
            raise ValueError(f'组织「{org["name"]}」已有角色「{name}」')
        call('/sys/role/add', method='POST', tenant_id=org['id'],
             data={'id': '', 'roleName': name, 'description': cfg.get('description') or '',
                   'tenantId': org['id'], 'roleCode': ''})
        return find_org_role(org, name)
    role = find_org_role(org, cfg['role'])
    if a == 'role_update':
        new = cfg.get('name') or role['roleName']
        if new != role['roleName'] and any(r['roleName'] == new for r in org_roles(org)):
            raise ValueError(f'组织「{org["name"]}」已有角色「{new}」')
        call('/sys/role/edit', method='POST', tenant_id=org['id'],
             data={'id': role['id'], 'roleName': new, 'roleCode': role['roleCode'], 'tenantId': org['id'],
                   'description': cfg['description'] if 'description' in cfg else role['description'] or ''})
        return find_org_role(org, role['id'])
    if a == 'role_delete':
        ms = role_members(org, role)
        if ms:  # 与界面一致：有成员不让删
            raise ValueError(f'角色「{role["roleName"]}」下还有 {len(ms)} 个成员，先 role_remove_members 再删: '
                             f'{[m["realname"] or m["username"] for m in ms]}')
        call('/sys/role/delete', method='DELETE', tenant_id=org['id'], params={'id': role['id']})
        if any(r['id'] == role['id'] for r in org_roles(org)):
            raise RuntimeError('删除后回读仍存在')
        return {'deleted': role['roleName'], 'remaining': [r['roleName'] for r in org_roles(org)]}
    if a == 'role_members':
        return role_members(org, role)
    if a in ('role_add_members', 'role_remove_members'):
        users = cfg.get('users') or []
        if not users:
            raise ValueError('JSON 必须提供 users（username / 姓名 / 手机号 / userId）')
        if a == 'role_add_members':
            call('/sys/user/addSysUserRole', method='POST', tenant_id=org['id'],
                 data={'roleId': role['id'], 'userIdList': org_users(org, users)})
        else:
            cur = role_members(org, role)
            ids = []
            for w in users:
                c = [m for m in cur if w in (m['userId'], m['username'], m['realname'])]
                if not c:
                    raise ValueError(f'「{w}」不是角色「{role["roleName"]}」的成员')
                ids.append(c[0]['userId'])
            call('/sys/user/deleteUserRoleBatch', method='DELETE', tenant_id=org['id'],
                 params={'roleId': role['id'], 'userIds': ','.join(ids)})
        return {'role': role['roleName'], 'members': role_members(org, role)}
    raise ValueError(f'未知 action: {a}')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--api-base', required=True)
    ap.add_argument('--token', required=True)
    ap.add_argument('--json')
    ap.add_argument('--config')
    ap.add_argument('--password', help='cancel / member_add / member_delete 用：密码，必须由用户提供')
    ap.add_argument('--secret', help='third_save 用：AppSecret，必须由用户提供')
    a = ap.parse_args()
    if a.json:
        cfg = json.loads(a.json)
    elif a.config:
        raw = open(a.config, 'rb').read()
        cfg = None
        for enc in ('utf-8-sig', 'gbk'):
            try:
                cfg = json.loads(raw.decode(enc))
                break
            except Exception:
                pass
        if cfg is None:
            raise SystemExit('无法解析 --config')
    else:
        raise SystemExit('必须提供 --json 或 --config')
    desform_utils.init_api(a.api_base, a.token)
    try:
        res = run(cfg, a.password, a.secret)
        print(json.dumps({'success': True, 'action': cfg.get('action'), 'result': res}, ensure_ascii=False, indent=2))
    except Exception as e:
        print(json.dumps({'success': False, 'action': cfg.get('action'), 'message': str(e)}, ensure_ascii=False, indent=2))
        sys.exit(1)


if __name__ == '__main__':
    main()
