import unittest

from minecraft_interface.player import verify


class GatherChecks(unittest.TestCase):
    def test_reconnect_requires_both_removal_and_exact_increment(self):
        plan = {"target": [17,63,-4], "minimumHealth": 20, "before": 2}
        request = dict(action="confirm-harvest", plan=plan)
        for removed, amount, expected in [(True,3,True), (True,2,False),
                                          (True,4,False), (False,3,False)]:
            state = dict(health=20, inventory=[dict(name="red_sand", count=amount)])
            events = [dict(event="login"), dict(event="ready", dimension="overworld", state=state),
                      dict(event="end", result=dict(removed=removed))]
            self.assertEqual(verify(request, events), expected)

    def test_wrong_target(self):
        request = dict(action="harvest", plan=dict(target=[17,63,-4], minimumHealth=20, before=0))
        events = [dict(event="login"), dict(event="ready", dimension="overworld",
                  state=dict(health=20, inventory=[])),
                  dict(event="end", result=dict(target=[16,63,-4], state=dict(health=20,
                       inventory=[dict(name="red_sand", count=1)])))]
        self.assertFalse(verify(request, events))
