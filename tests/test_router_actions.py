import unittest
from unittest.mock import Mock
from router_actions import execute, read_traffic


class ActionsTests(unittest.TestCase):
    def test_client_plan_only_changes_profile(self):
        api=Mock();api.command.side_effect=[[{'.id':'*1','service':'pppoe'}],[{'.id':'*2'}],[]]
        execute(api,{'action':'client-plan','id':'*1','profile':'fiber','name':'ignored','password':'ignored','disabled':True})
        self.assertEqual(api.command.call_args.args,('/ppp/secret/set','=.id=*1','=profile=fiber'))

    def test_client_creation_fixed_service(self):
        api=Mock();api.command.side_effect=[[{'.id':'*2'}],[],[]]
        execute(api,{'action':'client-create','name':'fixture','password':'fixture-password','profile':'fiber','service':'l2tp'})
        self.assertIn('=service=pppoe',api.command.call_args.args)

    def test_in_use_plan_cannot_be_deleted(self):
        api=Mock();api.command.side_effect=[[{'.id':'*2','name':'fiber'}],[{'.id':'*3'}]]
        with self.assertRaisesRegex(ValueError,'vinculado'):execute(api,{'action':'plan-delete','id':'*2'})
        self.assertEqual(api.command.call_count,2)

    def test_radius_id_is_never_writable(self):
        api=Mock()
        with self.assertRaises(ValueError):execute(api,{'action':'client-delete','id':'active:fixture'})
        api.command.assert_not_called()

    def test_arbitrary_command_denied(self):
        api=Mock()
        with self.assertRaises(ValueError):execute(api,{'action':'/system/reboot'})
        api.command.assert_not_called()

    def test_wrong_service_rejected(self):
        api=Mock();api.command.return_value=[{'.id':'*1','service':'pptp'}]
        with self.assertRaises(ValueError):execute(api,{'action':'client-delete','id':'*1'})
        self.assertEqual(api.command.call_count,1)

    def test_password_query_only_single_validated_local_secret(self):
        api=Mock();api.command.side_effect=[[{'.id':'*1','service':'pppoe'}],[{'password':'synthetic'}]]
        self.assertEqual(execute(api,{'action':'client-password','id':'*1'})['password'],'synthetic')
        self.assertEqual(api.command.call_args.args,('/ppp/secret/print','=.proplist=.id,password','?.id=*1'))
        api.command.side_effect=[[{'.id':'*1','service':'pppoe'}],[{}]]
        with self.assertRaisesRegex(ValueError,'sensitive'):execute(api,{'action':'client-password','id':'*1'})

    def test_traffic_uses_single_resolved_id_and_once(self):
        api=Mock();api.command.side_effect=[[{'.id':'*A','name':'ether1'}],[{'rx-bits-per-second':'1000000','tx-bits-per-second':'200000'}]]
        result=read_traffic(api,'ether1')
        self.assertEqual(result['rx_bps'],1000000)
        self.assertIn('=once=',api.command.call_args.args)
        self.assertIn('=interface=*A',api.command.call_args.args)

    def test_traffic_missing_interface_does_not_monitor_all(self):
        api=Mock();api.command.return_value=[]
        with self.assertRaises(ValueError):read_traffic(api,'removed-interface')
        self.assertEqual(api.command.call_count,1)

    def test_masked_password_is_not_returned_as_real(self):
        api=Mock();api.command.side_effect=[[{'.id':'*1','service':'pppoe'}],[{'password':'*****'}]]
        with self.assertRaisesRegex(ValueError,'sensitive'):execute(api,{'action':'client-password','id':'*1'})

    def test_disconnect_resolves_login_and_only_removes_current_pppoe_sessions(self):
        api=Mock();api.command.side_effect=[[{'name':'selected','service':'pppoe'}],[{'.id':'*A','name':'selected','service':'pppoe'},{'.id':'*B','name':'selected','service':'pppoe'}],[],[]]
        result=execute(api,{'action':'client-disconnect','id':'*1','confirmed':True,'name':'ignored','password':'ignored'})
        self.assertTrue(result['ok'])
        self.assertEqual(api.command.call_args_list[1].args,('/ppp/active/print','=.proplist=.id,name,service','?name=selected','?service=pppoe'))
        self.assertEqual([c.args for c in api.command.call_args_list[2:]],[('/ppp/active/remove','=.id=*A'),('/ppp/active/remove','=.id=*B')])

    def test_disconnect_requires_confirmation_and_refuses_unrelated_sessions(self):
        api=Mock()
        with self.assertRaises(ValueError):execute(api,{'action':'client-disconnect','id':'*1'})
        api.command.assert_not_called()
        for bad in [{'.id':'*A','name':'other','service':'pppoe'},{'.id':'*A','name':'selected','service':'pptp'},{'.id':'all','name':'selected','service':'pppoe'}]:
            api.command.reset_mock();api.command.return_value=[bad]
            with self.assertRaises(ValueError):execute(api,{'action':'client-disconnect','id':'active:selected','confirmed':True})
            self.assertEqual(api.command.call_count,1)

    def test_disconnect_offline_is_noop_and_radius_session_is_supported(self):
        api=Mock();api.command.return_value=[]
        result=execute(api,{'action':'client-disconnect','id':'active:selected','confirmed':True})
        self.assertIn('já está desconectado',result['message'])
        self.assertEqual(api.command.call_count,1)

    def test_disconnect_transport_failure_is_not_retried(self):
        api=Mock();api.command.side_effect=[[{'.id':'*A','name':'selected','service':'pppoe'}],OSError()]
        with self.assertRaises(OSError):execute(api,{'action':'client-disconnect','id':'active:selected','confirmed':True})
        self.assertEqual(api.command.call_count,2)


if __name__=='__main__':unittest.main()
