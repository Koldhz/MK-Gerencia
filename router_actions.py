"""Fixed RouterOS command vocabulary; callers must enforce the account role."""
import re


def value(data, key, required=True, maximum=128):
    text = data.get(key, '')
    if not isinstance(text, str) or len(text) > maximum or any(ord(c) < 32 for c in text) or (required and not text.strip()):
        raise ValueError('Campo inválido: ' + key)
    return text


def execute(api, data):
    action = data.get('action')
    if action == 'interface-list':
        rows = api.command('/interface/print', '=.proplist=.id,name,type,running,disabled')
        return {'ok':True, 'interfaces':[{'name':r.get('name',''), 'type':r.get('type',''), 'running':r.get('running')=='true', 'disabled':r.get('disabled')=='true'} for r in rows]}

    if action == 'client-disconnect':
        if data.get('confirmed') is not True: raise ValueError('Confirme a desconexão do cliente.')
        item_id = value(data, 'id', maximum=256)
        if item_id.startswith('active:'):
            login = value({'login':item_id[7:]}, 'login')
        else:
            if not re.fullmatch(r'\*[0-9A-Fa-f]+', item_id): raise ValueError('Cadastro inválido.')
            secrets = api.command('/ppp/secret/print', '=.proplist=name,service', '?.id='+item_id)
            if len(secrets) != 1 or secrets[0].get('service') not in {'pppoe','any'}: raise ValueError('Cadastro PPPoE não encontrado.')
            login = value({'login':secrets[0].get('name')}, 'login')
        sessions = api.command('/ppp/active/print', '=.proplist=.id,name,service', '?name='+login, '?service=pppoe')
        if len(sessions) > 64: raise ValueError('Muitas sessões para este cliente. Revise no MikroTik.')
        if any(row.get('name') != login or row.get('service') != 'pppoe' or not re.fullmatch(r'\*[0-9A-Fa-f]+', row.get('.id','')) for row in sessions):
            raise ValueError('Resposta de sessões inconsistente. Atualize a lista.')
        for row in sessions:
            api.command('/ppp/active/remove', '=.id='+row['.id'])
        return {'ok':True, 'message':f'{len(sessions)} sessão(ões) encerrada(s). O equipamento do cliente pode reconectar automaticamente.' if sessions else 'O cliente já está desconectado.'}

    if action not in {'client-password','client-create','client-update','client-delete','client-plan','plan-create','plan-update','plan-delete'}:
        raise ValueError('Operação inválida.')
    client = action.startswith('client-')
    path = '/ppp/secret' if client else '/ppp/profile'
    if not action.endswith('-create'):
        item_id = value(data, 'id')
        if not re.fullmatch(r'\*[0-9A-Fa-f]+', item_id): raise ValueError('Cadastro local inválido.')
        rows = api.command(path+'/print', '=.proplist=.id,name,service', '?.id='+item_id)
        if len(rows) != 1: raise ValueError('Cadastro não encontrado. Atualize a lista.')
        if client and rows[0].get('service') not in {'pppoe', 'any'}: raise ValueError('Cadastro não é PPPoE.')
    if action == 'client-password':
        rows = api.command('/ppp/secret/print', '=.proplist=.id,password', '?.id='+item_id)
        if len(rows) != 1 or 'password' not in rows[0] or re.fullmatch(r'\*+', rows[0].get('password','')):
            raise ValueError('O MikroTik não revelou a senha (campo ausente ou somente asteriscos). Em WinBox → System → Users, confira o grupo do usuário da API; em Groups, marque sensitive nesse grupo exclusivo, mantendo read, write e api. Depois consulte novamente. Se a senha real contém apenas asteriscos, confira diretamente no WinBox.')
        return {'ok': True, 'password': rows[0]['password']}
    if client and action not in {'client-delete'}:
        profile = value(data, 'profile')
        if not api.command('/ppp/profile/print', '=.proplist=.id', '?name='+profile): raise ValueError('Plano não encontrado.')
    if action == 'client-create':
        name = value(data, 'name')
        if api.command('/ppp/secret/print', '=.proplist=.id', '?name='+name): raise ValueError('Login já cadastrado.')
        words = ['=name='+name, '=password='+value(data,'password',maximum=512), '=profile='+profile, '=service=pppoe', '=comment='+value(data,'comment',False,256)]
    elif action == 'client-plan': words = ['=.id='+item_id, '=profile='+profile]
    elif action == 'client-update':
        words = ['=.id='+item_id, '=name='+value(data,'name'), '=profile='+profile, '=comment='+value(data,'comment',False,256)]
        if not isinstance(data.get('disabled'), bool): raise ValueError('Situação inválida.')
        words.append('=disabled='+('yes' if data['disabled'] else 'no'))
        if data.get('password'): words.append('=password='+value(data,'password',maximum=512))
    elif action in {'plan-create','plan-update'}:
        name, rate = value(data,'name'), value(data,'rate_limit',False,256)
        words = ['=name='+name, '=rate-limit='+rate, '=local-address='+value(data,'local_address',False), '=remote-address='+value(data,'remote_address',False)]
        if action == 'plan-update':
            if name != rows[0]['name']: raise ValueError('Renomear perfis existentes não é permitido; preserve os vínculos dos clientes.')
            words.insert(0,'=.id='+item_id)
    else:
        if action == 'plan-delete':
            if rows[0]['name'] in {'default', 'default-encryption'}: raise ValueError('Perfil padrão protegido.')
            if api.command('/ppp/secret/print', '=.proplist=.id', '?profile='+rows[0]['name']): raise ValueError('Plano vinculado a clientes. Troque os planos dos clientes antes de apagar.')
            # Also protect profiles selected as default by PPPoE servers.
            if api.command('/interface/pppoe-server/server/print', '=.proplist=.id', '?default-profile='+rows[0]['name']): raise ValueError('Plano usado pelo servidor PPPoE.')
        words = ['=.id='+item_id]
    command = '/add' if action.endswith('-create') else '/remove' if action.endswith('-delete') else '/set'
    api.command(path+command, *words)
    return {'ok': True, 'message': 'Alteração aplicada ao cadastro. Sessões ativas podem exigir reconexão para assumir o novo plano.'}


def read_traffic(api, interface):
    """One bounded sample from one exact interface; resolve names to an API ID."""
    name = value({'interface':interface}, 'interface')
    rows = api.command('/interface/print', '=.proplist=.id,name', '?name='+name)
    if len(rows) != 1 or not re.fullmatch(r'\*[0-9A-Fa-f]+', rows[0].get('.id','')):
        raise ValueError('Interface monitorada não encontrada.')
    samples = api.command('/interface/monitor-traffic', '=interface='+rows[0]['.id'], '=once=', '=.proplist=rx-bits-per-second,tx-bits-per-second')
    if len(samples) != 1: raise ValueError('Amostra de tráfego indisponível.')
    rx, tx = (int(samples[0][key]) for key in ('rx-bits-per-second','tx-bits-per-second'))
    if min(rx,tx) < 0: raise ValueError('Amostra de tráfego inválida.')
    return {'interface':name, 'rx_bps':rx, 'tx_bps':tx}
