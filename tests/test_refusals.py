"""Test how trainers react when ServUO refuses an action without a skill check."""

from unittest.mock import patch

from tests.trainer_support import TrainerTestCase, _make_mock_window

FIRST, SECOND = 0x12345, 0x23456


class RefusalCase(TrainerTestCase):
    """Drive trainers through the server's journal replies."""

    def setUp(self):
        """Start with an empty journal and a clock the test controls."""
        super().setUp()
        self.now = 1000.0
        clock = patch("packages.base.trainer.monotonic", side_effect=lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)
        self.window, self.elements = _make_mock_window()

    def act(self, trainer, reply=""):
        """Run one training action, then deliver the server's reply."""
        for mock in ("UseSkill", "UseObject", "TargetToObject", "Attack"):
            getattr(self.stealth_mock, mock).reset_mock()
        trainer._hint, trainer._skipped = "", False
        trainer._review_attempt()
        trainer.perform_skill()
        if reply:
            index = self.stealth_mock.HighJournal.return_value + 1
            self.stealth_mock.HighJournal.return_value = index
            self.stealth_mock.Journal.return_value = reply

    def targets(self):
        """Return the serials targeted by the last action."""
        calls = self.stealth_mock.TargetToObject.call_args_list
        return [call.args[0] for call in calls]

    def assert_skipped(self, trainer, text):
        """Check that nothing was done, and that the reason stays visible."""
        self.stealth_mock.UseSkill.assert_not_called()
        self.stealth_mock.TargetToObject.assert_not_called()
        self.stealth_mock.Attack.assert_not_called()
        self.assertTrue(trainer._skipped)
        self.assertIn(text, trainer._activity())

    def hold(self, *tooltips, graphic=0x13B9):
        """Hold one item per tooltip, starting with the right hand."""
        clilocs = {0x70 + n: ids for n, ids in enumerate(tooltips, 1)}
        layers = {n: 0x70 + n for n in range(1, len(tooltips) + 1)}
        self.stealth_mock.ObjAtLayer.side_effect = lambda n: layers.get(n, 0)
        self.addCleanup(setattr, self.stealth_mock.ObjAtLayer, "side_effect", None)
        self.stealth_mock.GetType.return_value = graphic
        self.stealth_mock.GetTooltipRec.side_effect = lambda serial: [
            {"Cliloc_ID": cliloc, "Params": []} for cliloc in clilocs.get(serial, ())
        ]


class SharedRefusalTests(RefusalCase):
    """Exercise the mechanism in the base classes."""

    def _anatomy(self):
        from packages.anatomy import Anatomy

        return Anatomy(self.window)

    def test_unseen_target_is_passed_over_and_tried_again_later(self):
        """A target behind a wall never reaches the skill check."""
        trainer = self._anatomy()
        self.act(trainer, "Target cannot be seen.")
        self.assertEqual(self.targets(), [FIRST])
        self.act(trainer)
        self.assertEqual(self.targets(), [SECOND])
        self.now += trainer._RETRY_SECONDS + 1
        self.assertTrue(trainer._usable(FIRST))

    def test_refused_target_is_replaced_until_the_refusal_expires(self):
        """Move on after a refusal, wait when none is left, then try again."""
        trainer = self._anatomy()
        self.act(trainer, "That cannot be inspected.")
        self.assertEqual(self.targets(), [FIRST])
        self.act(trainer, "That cannot be inspected.")
        self.assertEqual(self.targets(), [SECOND])
        self.act(trainer)
        self.assert_skipped(trainer, "the others were refused")
        self.assertEqual(trainer._cooldown_seconds(), min(2.0, trainer._wait_time))
        self.now += trainer._REFUSAL_SECONDS + 1
        self.act(trainer)
        self.assertEqual(self.targets(), [FIRST])

    def test_ordinary_reply_keeps_the_target(self):
        """A failed skill check is not a refusal."""
        trainer = self._anatomy()
        self.act(trainer, "You cannot quite get a sense of their physical traits.")
        self.act(trainer)
        self.assertEqual(self.targets(), [FIRST])

    def test_picked_target_is_reported_but_never_replaced(self):
        """The user's choice wins even when the server refuses it."""
        trainer = self._anatomy()
        trainer._custom_target_id = 0xCAFE
        self.act(trainer, "That cannot be inspected.")
        self.act(trainer)
        self.assertEqual(self.targets(), [0xCAFE])
        self.assertIn("picked target - That cannot be", trainer._activity())

    def test_skip_shortens_long_cooldowns(self):
        """Check again soon when no action was made."""
        from packages.healing import Healing

        trainer = Healing(self.window)
        self.act(trainer)
        self.assert_skipped(trainer, "at full health")
        self.assertEqual(trainer._cooldown_seconds(), 2.0)

    def test_refused_item_is_replaced(self):
        """Try backpack items after the held one is refused."""
        from packages.arms_lore import ArmsLore

        trainer = ArmsLore(self.window)
        self.act(trainer, "This is neither weapon nor armor.")
        self.assertEqual(self.targets(), [0x77777])
        self.act(trainer)
        self.assertEqual(self.targets(), [0x55555])

    def test_item_trainer_falls_back_to_sub_bag_when_top_level_is_empty(self):
        """Scan nested backpack items when FindType(ANY) returns nothing."""
        from packages.arms_lore import ArmsLore

        self.stealth_mock.ObjAtLayer.return_value = 0
        self.stealth_mock.FindType.return_value = 0
        self.stealth_mock.FindItem.return_value = 0
        self.stealth_mock.GetFindedList.return_value = [0x55555]
        self.act(ArmsLore(self.window))
        self.assertEqual(self.targets(), [0x55555])


class TrainerRefusalTests(RefusalCase):
    """Exercise the rules specific to each trainer."""

    def test_provocation_blames_the_second_creature_then_the_first(self):
        """Keep an accepted first creature until no partner is left for it."""
        from packages.provocation import Provocation

        third = 0x34567
        self.stealth_mock.GetFindedList.return_value = [FIRST, SECOND, third]
        trainer = Provocation(self.window)
        reply = "You have no chance of provoking those creatures."
        self.act(trainer, reply)
        self.assertEqual(self.targets(), [FIRST, SECOND])
        self.act(trainer, reply)
        self.assertEqual(self.targets(), [FIRST, third])
        self.act(trainer, "You can't incite that!")
        self.assertEqual(self.targets(), [SECOND, third])
        self.act(trainer)
        self.assert_skipped(trainer, "need 2 nearby mobiles")

    def test_provocation_passes_over_a_second_creature_it_cannot_attack(self):
        """Tame and invulnerable creatures are refused after the first cursor."""
        from packages.provocation import Provocation

        third = 0x34567
        self.stealth_mock.GetFindedList.return_value = [FIRST, SECOND, third]
        for refusal in (
            "You cannot perform negative acts on your target.",
            "Morgan the provisioner cannot be harmed.",
        ):
            with self.subTest(refusal=refusal):
                trainer = Provocation(self.window)
                trainer._custom_target_id = FIRST
                self.act(trainer)
                self.assertEqual(self.targets(), [FIRST, SECOND])
                accepted = "You play your music and your target becomes angered."
                with patch(
                    "packages.base.trainer.journal.lines_since",
                    return_value=(accepted, refusal),
                ):
                    self.act(trainer)
                self.assertEqual(self.targets(), [FIRST, third])

    def test_herding_passes_over_players_but_not_failed_checks(self):
        """One reply covers both; only an accepted animal asks for a place."""
        from packages.herding import Herding

        failed = "You don't seem to be able to persuade that to move."
        accepted = "Click where you wish the animal to go."
        for lines, expected in (
            ((failed,), SECOND),
            ((accepted, failed), FIRST),
        ):
            with self.subTest(lines=lines):
                trainer = Herding(self.window)
                self.act(trainer)
                with patch(
                    "packages.base.trainer.journal.lines_since", return_value=lines
                ):
                    self.act(trainer)
                self.assertEqual(self.targets()[0], expected)

    def test_bards_choose_an_instrument_once_until_it_is_lost(self):
        """Without one the first cursor would ask for an instrument."""
        from packages.discordance import Discordance
        from packages.peacemaking import Peacemaking
        from packages.provocation import Provocation

        for cls in (Discordance, Peacemaking, Provocation):
            with self.subTest(skill=cls.__name__):
                trainer = cls(self.window)
                self.act(trainer)
                self.stealth_mock.UseObject.assert_called_once_with(0x88888)
                self.act(trainer, "What instrument shall you play?")
                self.stealth_mock.UseObject.assert_not_called()
                self.act(trainer)
                self.stealth_mock.UseObject.assert_called_once_with(0x88888)

    def test_animal_lore_closes_its_previous_result(self):
        """ServUO refuses the skill while the result is open."""
        from packages.animal_lore import AnimalLore

        trainer = AnimalLore(self.window)
        self.stealth_mock.GetGumpsCount.return_value = 1
        self.stealth_mock.GetGumpSerial.side_effect = [0xA, 0xA, 0xB, 0xA].__getitem__
        self.act(trainer)
        self.stealth_mock.NumGumpButton.assert_not_called()
        self.stealth_mock.GetGumpsCount.return_value = 3
        self.act(trainer)
        self.stealth_mock.NumGumpButton.assert_called_once_with(2, 0)

    def test_veterinary_skips_people_and_healthy_animals(self):
        """Bandaging a person rolls Healing, and full health rolls nothing."""
        from packages.veterinary import Veterinary

        self.stealth_mock.GetType.side_effect = {FIRST: 0x190, SECOND: 0xC8}.get
        trainer = Veterinary(self.window)
        self.act(trainer)
        self.assertEqual(self.targets(), [SECOND])
        self.stealth_mock.GetMaxHP.return_value = 25
        self.stealth_mock.GetHP.return_value = 25
        self.act(trainer)
        self.assert_skipped(trainer, "no nearby injured pet/animal found")

    def test_veterinary_passes_over_disallowed_beneficial_target(self):
        """Skip a target ServUO refuses to let the player heal."""
        from packages.veterinary import Veterinary

        self.stealth_mock.GetType.side_effect = {FIRST: 0xC8, SECOND: 0xC8}.get
        trainer = Veterinary(self.window)
        self.act(trainer, "You cannot perform beneficial acts on your target.")
        self.assertEqual(self.targets(), [FIRST])
        self.act(trainer)
        self.assertEqual(self.targets(), [SECOND])

    def test_healing_continues_while_poisoned(self):
        """Curing poison also rolls the skill at full health."""
        from packages.healing import Healing

        self.stealth_mock.Poisoned.return_value = True
        self.act(Healing(self.window))
        self.assertEqual(self.targets(), [0x99999])

    def test_lockpicking_and_remove_trap_change_boxes(self):
        """An opened or disarmed box gives nothing until it is reset."""
        from packages.lockpicking import Lockpicking
        from packages.remove_trap import RemoveTrap

        self.stealth_mock.GetFindedList.return_value = [0x88888, SECOND]
        for cls, reply in (
            (Lockpicking, "The lock quickly yields to your skill."),
            (RemoveTrap, "That doesn't appear to be trapped."),
        ):
            with self.subTest(skill=cls.__name__):
                trainer = cls(self.window)
                self.act(trainer, reply)
                self.assertEqual(self.targets(), [0x88888])
                self.act(trainer, reply)
                self.assertEqual(self.targets(), [SECOND])
                self.act(trainer)
                self.assert_skipped(trainer, "left in backpack")
                trainer._custom_target_id = 0xCAFE
                self.act(trainer)
                self.assertEqual(self.targets(), [0xCAFE])

    def test_taming_skips_own_pets(self):
        """Only the player's own pets can be renamed."""
        from packages.animal_taming import AnimalTaming

        self.stealth_mock.MobileCanBeRenamed.side_effect = lambda s: s == FIRST
        self.addCleanup(
            setattr, self.stealth_mock.MobileCanBeRenamed, "side_effect", None
        )
        self.act(AnimalTaming(self.window))
        self.assertEqual(self.targets(), [SECOND])

    def test_snooping_ignores_npcs_except_pack_animals(self):
        """ServUO rejects ordinary NPC packs."""
        from packages.snooping import Snooping

        trainer = Snooping(self.window)
        self.act(trainer)
        self.stealth_mock.UseObject.assert_not_called()
        self.assert_skipped(trainer, "player or pack animal")
        self.stealth_mock.GetType.return_value = 0x123
        self.act(trainer)
        self.stealth_mock.UseObject.assert_called_once_with(0xBBBB)

    def test_stealing_picks_the_weight_nearest_an_even_chance(self):
        """Select by weight; refusals blame the item or its owner."""
        from packages.stealing import Stealing

        weights = {FIRST: 12, SECOND: 5, 0x3: 7, 0x4: 1}
        self.stealth_mock.GetTooltipRec.side_effect = lambda serial: [
            {"Cliloc_ID": 1072789, "Params": [str(weights.get(serial, 1))]}
        ]
        trainer = Stealing(self.window)
        self.act(trainer)
        self.assert_skipped(trainer, "free both hands")
        self.stealth_mock.ObjAtLayer.return_value = 0
        self.stealth_mock.GetFindedList.return_value = list(weights)
        self.act(trainer, "You can't steal that!")
        self.assertEqual(self.targets(), [SECOND])
        self.act(trainer, "You can't steal from vendors.")
        self.assertEqual(self.targets(), [0x3])
        victim = trainer._target_id
        self.act(trainer)
        self.assertFalse(trainer._usable(victim))
        self.assertTrue(trainer._usable(0x3))

    def test_stealing_passes_over_a_victim_it_cannot_harm(self):
        """The whole creature is off limits, not only the chosen item."""
        from packages.stealing import Stealing

        self.stealth_mock.ObjAtLayer.return_value = 0
        self.stealth_mock.GetTooltipRec.side_effect = lambda _serial: [
            {"Cliloc_ID": 1072789, "Params": ["5"]}
        ]
        trainer = Stealing(self.window)
        self.act(trainer, "You cannot perform negative acts on your target.")
        victim = trainer._target_id
        self.assertEqual(len(self.targets()), 1)
        self.act(trainer)
        self.assertFalse(trainer._usable(victim))
        self.assertNotEqual(trainer._target_id, victim)

    def test_poisoning_uses_a_potion_that_can_gain(self):
        """Never waste a potion outside its skill range."""
        from packages.poisoning import Poisoning

        clilocs = {FIRST: 1041322, SECOND: 1041324}
        self.stealth_mock.GetType.return_value = 0x0F52
        self.stealth_mock.GetTooltipRec.side_effect = lambda serial: [
            {"Cliloc_ID": clilocs.get(serial, 1), "Params": []}
        ]
        for skill, potion in ((50.0, FIRST), (75.0, SECOND)):
            self.stealth_mock.GetSkillCurrentValue.return_value = skill
            self.act(Poisoning(self.window))
            self.assertEqual(self.targets(), [potion, 0x77777])
        clilocs[SECOND] = 1041322
        trainer = Poisoning(self.window)
        self.act(trainer)
        self.assert_skipped(trainer, "no poison potion that can gain at 75.0")

    def _mock_ground_and_mobiles(self, corpses):
        """Route Stealth's shared find buffer for corpses vs mobiles."""
        results = []

        def find_types(graphics, _hues, _containers, _in_sub):
            """Return matching corpses and populate the shared find buffer."""
            results[:] = corpses if graphics == [0x2006] else []
            return results[0] if results else 0

        def find_notoriety(_graphic, _notoriety):
            """Return nearby mobiles and populate the shared find buffer."""
            results[:] = [FIRST, SECOND]
            return results[0]

        self.stealth_mock.FindTypesArrayEx.side_effect = find_types
        self.stealth_mock.FindNotoriety.side_effect = find_notoriety
        self.stealth_mock.GetFindedList.side_effect = lambda: list(results)
        for name in ("FindTypesArrayEx", "FindNotoriety", "GetFindedList"):
            self.addCleanup(
                setattr, getattr(self.stealth_mock, name), "side_effect", None
            )

    def test_forensics_uses_corpses_until_mobiles_can_gain(self):
        """Corpses roll from 30 and mobiles from 36."""
        from packages.forensic_evaluation import ForensicEvaluation

        corpses = []
        self._mock_ground_and_mobiles(corpses)
        for skill, found, expected in (
            (20.0, [0x55555], []),
            (32.0, [0x55555], [0x55555]),
            (32.0, [], []),
            (40.0, [], [FIRST]),
            (70.0, [0x55555], [FIRST]),
        ):
            with self.subTest(skill=skill, found=found):
                corpses[:] = found
                self.stealth_mock.GetSkillCurrentValue.return_value = skill
                self.act(ForensicEvaluation(self.window))
                self.assertEqual(self.targets(), expected)

    def test_forensics_skips_excluded_corpses(self):
        """A passed-over corpse is skipped for another corpse or mobile."""
        from packages.forensic_evaluation import ForensicEvaluation

        corpse_a, corpse_b = 0x55555, 0x66666
        self._mock_ground_and_mobiles([corpse_a, corpse_b])
        self.stealth_mock.GetSkillCurrentValue.return_value = 40.0
        trainer = ForensicEvaluation(self.window)
        trainer._pass_over(corpse_a, "cannot inspect", 60.0)
        self.act(trainer)
        self.assertEqual(self.targets(), [corpse_b])
        trainer._pass_over(corpse_b, "cannot inspect", 60.0)
        self.act(trainer)
        self.assertEqual(self.targets(), [FIRST])

    def test_regeneration_skills_wait_while_full(self):
        """Neither skill rolls once there is nothing to regenerate."""
        from packages.focus import Focus
        from packages.meditation import Meditation

        # Unknown maxima (0) must not be treated as full.
        self.stealth_mock.Mana.return_value = 0
        self.stealth_mock.MaxMana.return_value = 0
        self.stealth_mock.Stam.return_value = 0
        self.stealth_mock.MaxStam.return_value = 0
        meditation, focus = Meditation(self.window), Focus(self.window)
        self.act(meditation)
        self.assertFalse(meditation._skipped)
        self.act(focus)
        self.assertFalse(focus._skipped)

        self.stealth_mock.Mana.return_value = 100
        self.stealth_mock.MaxMana.return_value = 100
        self.stealth_mock.MaxStam.return_value = 100
        meditation, focus = Meditation(self.window), Focus(self.window)
        self.act(meditation)
        self.assert_skipped(meditation, "spend mana")
        self.act(focus)
        self.assertFalse(focus._skipped)
        self.stealth_mock.Stam.return_value = 100
        self.act(focus)
        self.assert_skipped(focus, "spend stamina or mana")

    def test_notice_reports_the_character_problem(self):
        """Show why Meditation cannot work without dropping the attempt."""
        from packages.meditation import Meditation

        trainer = Meditation(self.window)
        self.act(trainer, "Regenerative forces cannot penetrate your armor.")
        self.act(trainer)
        self.stealth_mock.UseSkill.assert_called_once_with("Meditation")
        self.assertIn("penetrate your armor", trainer._activity())

    def test_combat_requires_equipment_that_uses_the_skill(self):
        """Attack only when the held items can raise the trained skill."""
        from packages import combat

        sword, bow, best = (1061172,), (1061175,), (1061172, 1060400)
        shield, torch = (1060448,), (1042886,)
        for cls, tooltips, attacks in (
            (combat.Swordsmanship, [sword], True),
            (combat.Swordsmanship, [bow], False),
            (combat.Swordsmanship, [], False),
            (combat.Swordsmanship, [()], True),
            (combat.Fencing, [best], True),
            (combat.Archery, [bow], True),
            (combat.Wrestling, [], True),
            (combat.Wrestling, [shield], True),
            (combat.Wrestling, [sword], False),
            (combat.Parrying, [sword, shield], True),
            (combat.Parrying, [sword, torch], False),
            (combat.Parrying, [], False),
            (combat.Tactics, [], True),
        ):
            with self.subTest(skill=cls.__name__, held=tooltips):
                self.hold(*tooltips)
                trainer = cls(self.window)
                self.act(trainer)
                if attacks:
                    self.stealth_mock.Attack.assert_called_once_with(FIRST)
                else:
                    self.assert_skipped(trainer, "equip")

    def test_parrying_without_a_shield_needs_bushido(self):
        """A melee weapon parries only with enough Bushido."""
        from packages.combat import _equipment_problem

        for tooltip, bushido, works in (
            ((1061172,), 55.0, False),
            ((1061172,), 61.0, True),
            ((1061172, 1061171), 55.0, True),
            ((1061175, 1061171), 100.0, False),
        ):
            with self.subTest(tooltip=tooltip, bushido=bushido):
                self.hold(tooltip)
                self.stealth_mock.GetSkillCurrentValue.return_value = bushido
                self.assertEqual(not _equipment_problem("Parrying"), works)

    def test_stealth_explains_the_armor_requirement(self):
        """Above 60, light armor always succeeds and gives nothing."""
        from packages.stealth_skill import StealthSkill

        self.stealth_mock.Hidden.return_value = True
        self.stealth_mock.GetSkillCurrentValue.return_value = 80.0
        trainer = StealthSkill(self.window)
        self.act(trainer)
        self.stealth_mock.UseSkill.assert_called_once_with("Stealth")
        self.assertIn("armor rating above 10", trainer._activity())

    def test_smoke_only_skill_refusals_and_notices(self):
        """Cover refusal, retry and notice paths for the remaining simple skills."""
        from packages.begging import Begging
        from packages.evaluating_intelligence import EvaluatingIntelligence
        from packages.herding import Herding
        from packages.spirit_speak import SpiritSpeak
        from packages.taste_identification import TasteIdentification

        beg = Begging(self.window)
        self.act(beg, "Perhaps just asking would work better.")
        self.act(beg)
        self.assertEqual(self.targets(), [SECOND])

        eval_int = EvaluatingIntelligence(self.window)
        self.act(eval_int, "He looks smart enough to remember the news.")
        self.act(eval_int)
        self.assertEqual(self.targets(), [SECOND])

        herding = Herding(self.window)
        self.act(herding, "That animal looks tame already.")
        self.assertEqual(self.targets(), [FIRST, 0x99999])
        self.act(herding)
        self.assertEqual(self.targets(), [SECOND, 0x99999])

        taste = TasteIdentification(self.window)
        self.act(taste, "That's not something you can taste.")
        self.assertEqual(self.targets(), [0x77777])
        self.act(taste)
        self.assertEqual(self.targets(), [0x55555])

        spirit = SpiritSpeak(self.window)
        self.act(spirit, "You lack the mana required to use this skill.")
        self.act(spirit)
        self.assertIn("lack the mana", spirit._activity())

    def test_mace_and_throwing_equipment_checks(self):
        """Require a mace or throwing weapon unless the weapon uses best skill."""
        from packages import combat

        mace, throw, bow, best = (1061173,), (1112075,), (1061175,), (1061172, 1060400)
        for cls, tooltips, attacks in (
            (combat.MaceFighting, [mace], True),
            (combat.MaceFighting, [best], True),
            (combat.MaceFighting, [bow], False),
            (combat.Throwing, [throw], True),
            (combat.Throwing, [best], True),
            (combat.Throwing, [bow], False),
        ):
            with self.subTest(skill=cls.__name__, held=tooltips):
                self.hold(*tooltips)
                trainer = cls(self.window)
                self.act(trainer)
                if attacks:
                    self.stealth_mock.Attack.assert_called_once_with(FIRST)
                else:
                    self.assert_skipped(trainer, "equip")
