"""Give chat orders through the real live session, bridge and adapter in a simulated 3D world."""
import asyncio
import contextlib
import io
import json
import math
import os
import random
import re
import sys
import tempfile
import threading
from datetime import datetime, timedelta, timezone
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, HTTPServer
from math import hypot
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from ai_agent_core import state
from minecraft_interface import live, player, sites
from minecraft_knowledge.resolver import resolve
from minecraft_interface.configuration import Configuration
from minecraft_knowledge.resolver import merge
from minecraft_knowledge.vanilla import DEFAULT

COME = dict(say="Agent, come here")
START = [.5, 64, .5]
MEADOW = dict(trees=[[4, 0], [4, 6], [-5, 2], [-3, -6], [1, 9]])


def pool(xs, zs, name="water", y=63):
    return {f"{x},{y},{z}": name for x in xs for z in zs}


def wall(cells, height=3):
    return {f"{x},{y},{z}": "stone" for x, z in cells for y in range(64, 64+height)}


NEARBY = dict(expedition=dict(local=[], step=24, rings=1, hop=12))
ISLAND = dict(chart=dict(out=64, view=3))
TREETOP = {f"40,{y},0": "oak_log" for y in range(60, 71)} | {f"{x},71,{z}": "oak_leaves" for x in range(39, 42) for z in range(-1, 2)}
EAGER = dict(NEARBY, campaign=dict(idle_seconds=5, retry_seconds=5, tries=2))
SEARCHING, SAILING, FIGHTING = "searching", "sailing", "fighting"
ORE = {f"{x},64,{z}": "iron_ore" for x, z in ((10, -3), (13, -5), (11, 5))}



def plot(plants, xs=(4, 5, 6, 7, 9, 10, 11, 12), zs=range(-3, 5)):
    """Fields on both sides of a channel under lily pads, as on the farm at home. `plants` gives what grows at a place."""
    channel = {f"8,{y},{z}": name for z in zs for y, name in ((63, "water"), (64, "lily_pad"))}
    return channel | {f"{x},63,{z}": "farmland" for x in xs for z in zs} | {f"{x},64,{z}": p for x in xs for z in zs if (p := plants(x, z))}


def framed(border):
    """The same field with a border set into the ground."""
    ring = [(x, z) for x in range(3, 14) for z in range(-4, 6) if x in (3, 13) or z in (-4, 5)]
    return plot(lambda x, z: "wheat:7") | {f"{x},63,{z}": border for x, z in ring}


ALERT = dict(initiative=dict(idle_seconds=5), farm=dict(search=0))
FARMER = dict(at=[-2.5, 64, 2.5])


# One item of a kind in every place of the bag.
BAG = dict.fromkeys(("iron_sword crafting_table dirt andesite diorite granite gravel sand red_sand flint bone egg string feather leather gunpowder rotten_flesh spider_eye "
                     "wheat wheat_seeds sugar_cane pumpkin_seeds lily_pad saddle brown_mushroom raw_copper raw_iron coal white_carpet tuff clay_ball paper book "
                     "glass gold_ingot spruce_sapling").split(), 9)


def farmhand(*orders):
    return dict(FARMER, script=[dict(say="Agent, this is home"), *(dict(say=f"Agent, {text}", replies=n) for text, n in orders)])


PATIENT = dict(ALERT, initiative=dict(idle_seconds=9999))
WORKSHOP = dict(redstone=10, stick=10, stone=5, cobblestone=40, coal=8, oak_log=10, oak_planks=20, bread=20)

CANE = pool(range(4, 9), range(8, 12)) | {f"{x},{64+n},7": "sugar_cane" for x, height in ((4, 1), (5, 3), (7, 2)) for n in range(height)}

# A house of 7 by 7 inside with a door in the south, too far from home to be seen from there, and a table outside.
CLOSET = {f"{x},{y},{z}": "oak_planks" for x in range(42, 51) for z in range(-12, -3) for y in range(64, 69) if y == 68 or x in (42, 50) or z in (-12, -4)} | {
    "46,64,-4": "oak_door:11", "46,65,-4": "oak_door:3", "3,64,3": "crafting_table"}

# One with its chests in place.
FITTED = dict(blocks=CLOSET, stock=dict(stone_pickaxe=1), marks=[dict(name="closet", position=[46, 66, -3], sign=True)], halves={"43,64,-6": "43,64,-7", "43,64,-9": "43,64,-10"},
    signs={"46,66,-3": dict(facing="south", text="Closet"), "44,64,-6": dict(facing="east", text="Stones"), "44,64,-9": dict(facing="east", text="Unsorted")},
    closet=[dict(words=[word], facing="east", blocks=[[43, 64, z], [43, 64, z+1]], stands=[[44, 64, z], [44, 64, z+1]]) for word, z in (("stones", -7), ("unsorted", -10))])

# The same with 11 by 11 inside: from the door he cannot see into the far corners.
LARGE = {f"{x},{y},{z}": "oak_planks" for x in range(40, 53) for z in range(-16, -3) for y in range(64, 69) if y == 68 or x in (40, 52) or z in (-16, -4)} | {
    "46,64,-4": "oak_door:11", "46,65,-4": "oak_door:3", "3,64,3": "crafting_table"}

# A furnace that hoppers fill from two chests and empty into a third.
TOWER = {"7,65,6": "hopper", "7,66,6": "furnace", "7,67,6": "hopper", "8,66,6": "hopper"}
LABELS = {"7,64,7": dict(facing="south", text="Smelted"), "8,67,7": dict(facing="south", text="Fuel"), "7,68,7": dict(facing="south", text="Unsmelted")}

# The same with the fuel on the side he comes from, where it hides the chest on top.
BEHIND = {"7,65,6": "hopper", "7,66,6": "furnace", "7,67,6": "hopper", "6,66,6": "hopper"} | {at: "stone" for at in ("7,64,5", "7,65,5", "7,66,5", "7,67,5", "7,68,5", "6,66,5", "6,67,5")}
LABELS_BEHIND = {"7,64,7": dict(facing="south", text="Smelted"), "6,67,7": dict(facing="south", text="Fuel"), "7,68,7": dict(facing="south", text="Unsmelted")}

# Stems in a row, each with its fruit on the grass to the east.
POND = pool(range(-16, -11), range(8, 13))
PATCH = {f"7,63,{z}": "farmland" for z in range(-2, 3)} | {f"7,64,{z}": "attached_pumpkin_stem:3" for z in range(-2, 3)} | {f"8,64,{z}": "pumpkin" for z in range(-2, 3)}

# A recipe that is not in the game: a bell from three stones over two sticks.
OWN = dict(width=3, cells=[["cobblestone"]]*3 + [["stick"], [], ["stick"]], makes="bell")

# Stairs to the east, one block down at every step, with ore in the wall and rock all around.
STAIRS = {f"{7+n},{64-n+h},0": "air" for n in range(20) for h in (-1, 0, 1, 2)} | {"20,52,1": "iron_ore", "20,51,1": "iron_ore", "20,52,2": "iron_ore"}
RUBBLE = [f"15,{y},0" for y in range(55, 59)]  # What closes the stairs halfway up.
MINER = dict(blocks=STAIRS, seconds=110, stock=dict(iron_sword=1), containers={"-3,64,-3": dict(cobblestone=8, torch=20, stone_pickaxe=1, bread=5)})
SHORT = dict(ALERT, mine=dict(trip=8), initiative=dict(idle_seconds=9999))


def miner(*script):
    return dict(FARMER, script=[dict(say="Agent, this is home"), dict(replies=1, to=[6.5, 64, .5], say="Agent, this is the mine"),
                                dict(replies=2, say="Agent, go mining"), *script])


def lake(x, z, size=8):
    """Still lava in the ground, two deep in the middle."""
    return pool(range(x, x+size), range(z, z+size), "lava") | pool(range(x+3, x+size-2), range(z+3, z+size-2), "lava", 62)


# A comparator without quartz: everything is there but what lies in the Nether, and the obsidian for the way there.
QUEST = dict(orders=3, fluids=True, policy=dict(ALERT, goals=dict(chores=0)), blocks=pool(range(4, 9), range(8, 12)) | {"-3,64,3": "crafting_table"},
             containers={"-3,64,-3": dict(WORKSHOP, diamond_pickaxe=1, bucket=1, flint=3, iron_ingot=9, gold_ingot=9)}, stock=dict(stone_pickaxe=1, iron_sword=1),
             player=farmhand(("make a comparator", 1)))
# The other world: a cave with the portal at its edge, and quartz in the wall at the other side. With a portal at home that is lit already.
VEIN = {f"{x},{y},14": "nether_quartz_ore" for x in range(3, 8) for y in (70, 71, 72)}
NETHER = dict(gate=[0, 70, 0], rooms=[[-6, 70, 1, 12, 75, 13]], blocks=VEIN)
READY = {"-3,64,-3": QUEST["containers"]["-3,64,-3"] | dict(obsidian=12)}
TRIP = dict(QUEST, containers=READY, nether=NETHER, visits=1, seconds=80)

OUTSET = ["settled", "Hermione noted", "Hermione counting", "Caesar idea_mine", "withdrew", "descending"]
# Expected replies, then whether he must end up beside the player.
SCENARIOS = {
    "open ground": (dict(player=dict(at=[20.3, 64, 9.7], script=[COME])), ["coming", "arrived"], True),
    "already beside": (dict(player=dict(at=[2, 64, .5], script=[COME])), ["arrived"], True),
    "owner walks on": (dict(player=dict(at=[14.5, 64, .5], script=[COME, dict(after=6, to=[14.5, 64, 15.5])])),
                       ["coming", "arrived"], True),
    "stop on the way": (dict(player=dict(at=[30.5, 64, .5], script=[COME, dict(after=7, say="Agent stop")])),
                        ["coming", "stopped"], False),
    "small talk does not stop him": (dict(player=dict(at=[16.5, 64, .5], script=[
        COME, dict(after=5, say="nice weather")])), ["coming", "arrived"], True),
    "strangers are ignored": (dict(player=dict(at=[16.5, 64, .5], script=[
        dict(COME, **{"from": "stranger"}), COME, dict(after=5, say="Agent stop", **{"from": "stranger"})])),
        ["coming", "arrived"], True),
    "unknown request first": (dict(player=dict(at=[8.5, 64, .5], script=[
        dict(say="Agent, dance"), dict(COME, replies=1)])), ["unknown", "coming", "arrived"], True),
    "up a hill": (dict(player=dict(at=[14.5, 68, .5], script=[COME]), terraces=[
        dict(axis="x", rise=1, **{"from": x}) for x in (3, 6, 8, 11)]), ["coming", "arrived"], True),
    "down a hill": (dict(ground=67, start=[.5, 68, .5], player=dict(at=[14.5, 64, 4.5], script=[COME]), terraces=[
        dict(axis="x", rise=-1, **{"from": x}) for x in (3, 6, 8, 11)]), ["coming", "arrived"], True),
    "around a pond": (dict(player=dict(at=[18.5, 64, .5], script=[COME]), blocks=pool(range(5, 12), range(-9, 7))),
                      ["coming", "arrived"], True),
    "out of a dead end": (dict(player=dict(at=[16.5, 64, .5], script=[COME]), blocks=wall(
        [(9, z) for z in range(-6, 7)] + [(x, z) for x in range(2, 9) for z in (-6, 6)])), ["coming", "arrived"], True),
    "island": (dict(player=dict(at=[16.5, 64, .5], script=[COME]), blocks=pool(
        [*range(-9, -3), *range(4, 10)], range(-9, 10)) | pool(range(-9, 10), [*range(-9, -3), *range(4, 10)])),
        ["swimming", "coming", "arrived"], True),
    "swims a moat": (dict(player=dict(at=[16.5, 64, .5], script=[COME]), blocks=pool(
        [*range(-6, -3), *range(4, 7)], range(-6, 7)) | pool(range(-6, 7), [*range(-6, -3), *range(4, 7)])),
        ["coming", "learned_swim", "arrived"], True),
    "swims further once he knows how": (dict(player=dict(at=[24.5, 64, .5], script=[COME]), orders=2, blocks=pool(
        range(4, 7), range(-40, 41)) | pool(range(28, 34), range(-40, 41)), **{}) | dict(player=dict(at=[24.5, 64, .5], script=[
        COME, dict(replies=3, to=[40.5, 64, .5]), dict(COME, wait=5)])), ["coming", "learned_swim", "arrived", "coming", "arrived"], True),
    "gets out of deep water": (dict(start=[.5, 62, .5], player=dict(at=[14.5, 64, .5], script=[COME]), blocks={
        f"{x},{y},{z}": "water" for x in range(-5, 6) for z in range(-5, 6) for y in (60, 61, 62, 63)}),
        None, True),
    "drops two blocks": (dict(ground=66, start=[.5, 67, .5], player=dict(at=[14.5, 65, .5], script=[COME]), terraces=[
        dict(axis="x", rise=-2, **{"from": 5})]), ["coming", "learned_drop", "arrived"], True),
    "through large ferns": (dict(player=dict(at=[14.5, 64, .5], script=[COME]), blocks={
        f"{x},64,{z}": "large_fern" for x in range(4, 9) for z in range(-24, 25)}), ["coming", "learned_plant", "arrived"], True),
    "through low leaves": (dict(player=dict(at=[14.5, 64, .5], script=[COME]), blocks={
        f"6,{y},{z}": "oak_leaves" for z in range(-24, 25) for y in (64, 65)}), ["coming", "learned_leaves", "arrived"], True),
    "up a grassy bank": (dict(player=dict(at=[14.5, 66, .5], script=[COME]), blocks={f"{x},{y},{z}": "short_grass"
        for x, y in ((5, 65), (6, 65), (8, 66), (9, 66)) for z in range(-24, 25)}, terraces=[
        dict(axis="x", rise=1, **{"from": x}) for x in (5, 8)]), None, True),
    "owner on a tower": (dict(player=dict(at=[8.5, 70, .5], script=[COME]), blocks={
        f"8,{y},0": "stone" for y in range(64, 70)}), ["blocked"], False),
    "owner out of range": (dict(player=dict(at=[70.5, 64, .5], script=[COME])), ["unseen"], False),
    "owner leaves on the way": (dict(player=dict(at=[25.5, 64, .5], script=[COME, dict(after=6, gone=True)])),
                                ["coming", "unseen"], False),
    "make a stone pickaxe": (dict(MEADOW, player=dict(at=[2.5, 64, 2.5], script=[
        dict(say="Agent, make a stone pickaxe")])), ["Caesar needs", "made"], None),
    "already made": (dict(MEADOW, stock=dict(stone_pickaxe=1), player=dict(at=[2.5, 64, 2.5], script=[
        dict(say="Agent, make a stone pickaxe")])), ["have"], None),
    "two of an item": (dict(MEADOW, player=dict(at=[2.5, 64, 2.5], script=[
        dict(say="Agent, make two crafting tables")])), ["Caesar needs", "made"], None),
    "unknown item": (dict(player=dict(at=[2.5, 64, 2.5], script=[
        dict(say="Agent, build a castle")])), ["cannot"], None),
    "nothing to make it from": (dict(player=dict(at=[2.5, 64, 2.5], script=[
        dict(say="Agent, make a diamond sword")])), ["Caesar needs", "Hermione origin", "wish_kept"], None),
    "nearly a known order": (dict(player=dict(at=[2.5, 64, 2.5], script=[dict(say="Agent, take the stocks"), dict(say="Agent, where are you", replies=1)])), ["guess", "whereabouts"], None),
    "no wood anywhere": (dict(policy=NEARBY, player=dict(at=[2.5, 64, 2.5], script=[
        dict(say="Agent, make a crafting table")])), ["Caesar needs", "searching*", "nowhere"], None),
    "stop while working": (dict(MEADOW, player=dict(at=[2.5, 64, 2.5], script=[
        dict(say="Agent, make a stone pickaxe"), dict(say="Agent, stop", replies=1, wait=120)])), ["Caesar needs", "stopped"], None),
    "called away from work": (dict(MEADOW, player=dict(at=[10.5, 64, 10.5], script=[
        dict(say="Agent, make a stone pickaxe"), dict(say="Agent, come here", replies=1, wait=120)])),
        ["Caesar needs", "coming", "arrived"], True),
    "small talk and another order while working": (dict(MEADOW, player=dict(at=[2.5, 64, 2.5], script=[
        dict(say="Agent, make a stone pickaxe"), dict(say="nice weather", replies=1, wait=60),
        dict(say="Agent, make a stick", replies=1, wait=150)]), orders=2), ["Caesar needs", "queued", "made", "Caesar supplied", "made"], None),
    "food from a chest": (dict(food=12, containers={"9,64,3": dict(porkchop=1, beef=3, cooked_porkchop=2)},
        player=dict(at=[2.5, 64, 2.5], script=[dict(say="Agent, get food")])), ["fetching", "fed", "ate"], None),
    "only raw pork in the chest": (dict(food=12, containers={"9,64,3": dict(porkchop=4)}, player=dict(at=[2.5, 64, 2.5],
        script=[dict(say="Agent, get food")])), ["fetching", "foodless"], None),
    "no chest": (dict(player=dict(at=[2.5, 64, 2.5], script=[dict(say="Agent, get food")])), ["fetching", "foodless"], None),
    "chest behind a pond": (dict(food=5, containers={"14,64,0": dict(beef=9)}, blocks=pool(range(5, 9), range(-6, 7)),
        player=dict(at=[2.5, 64, 2.5], script=[dict(say="Agent, get food")])), ["fetching", "fed", "ate"], None),
    "eats what he carries": (dict(food=10, stock=dict(bread=2, porkchop=2), player=dict(at=[14.5, 64, 2.5], script=[
        dict(COME, replies=1)])), ["ate", "coming", "arrived"], True),
    "hungry with raw pork only": (dict(food=9, stock=dict(porkchop=2), player=dict(at=[14.5, 64, 2.5], script=[
        dict(COME, replies=1)])), ["hungry", "coming", "arrived"], True),
    "questions about things he does not know": (dict(orders=5, seconds=40, player=farmhand(("are there cows on this island?", 1), ("where are the cows?", 2), ("how do I make a cow?", 3), ("where do cows come from?", 4)),
        says="I don't keep track of cows on this island yet"), None, None),
    "gets himself something to eat": (dict(orders=2, seconds=60, food=8, heals=True, policy=dict(ALERT, initiative=dict(idle_seconds=2, priority=["tidy"])),
        containers={"-3,64,-3": dict(bread=6)}, player=farmhand(), says="I ate some bread"), None, None),
    "bakes when he is hungry and there is no bread": (dict(orders=2, seconds=90, food=8, heals=True, policy=dict(ALERT, initiative=dict(idle_seconds=2, priority=["tidy"])), blocks={"3,64,3": "crafting_table"},
        containers={"-3,64,-3": dict(wheat=30)}, player=farmhand(), says="I ate some bread"), None, None),
    "works on the farm when there is nothing to eat": (dict(orders=3, seconds=90, food=8, policy=dict(ALERT, initiative=dict(idle_seconds=2, priority=["mine", "farm"])), blocks=plot(lambda x, z: "wheat:7"),
        containers={"-3,64,-3": dict(oak_log=4)}, player=farmhand(), says="I ate some bread"), None, None),
    "comes up by himself after signing in down in the mine": (dict(MINER, orders=3, seconds=110, then=60, cut=True, policy=dict(ALERT, mine=dict(trip=8), initiative=dict(idle_seconds=2, check_minutes=.005, priority=["mine"])), player=miner(),
        strayed=dict(at=[17.5, 53, .5], blocks={}), later=[dict(wait=999999, say="Agent, stop")], unsaid="safe way home"), "back_home", None),
    "fetches food before work": (dict(MEADOW, food=6, containers={"-3,64,-2": dict(cooked_beef=2)},
        player=dict(at=[2.5, 64, 2.5], script=[dict(say="Agent, make a stick")])), ["fetching", "fed", "ate", "Caesar needs", "made"], None),
    "stop on the way to food": (dict(containers={"-14,64,0": dict(bread=2)}, player=dict(at=[2.5, 64, 2.5], script=[
        dict(say="Agent, get food"), dict(say="Agent, stop", after=4)])), ["fetching", "stopped"], None),
    "zombie while idle": (dict(mobs=[dict(name="zombie", at=[7.5, 64, .5], hurts=1)], player=dict(at=[-20.5, 64, .5], script=[
        dict(COME, replies=2)])), None, True),
    "zombie on the way": (dict(mobs=[dict(name="zombie", at=[14.5, 64, 6.5], speed=.05)], player=dict(at=[24.5, 64, .5],
        script=[COME])), None, None),
    "creeper while working": (dict(MEADOW, mobs=[dict(name="creeper", at=[14.5, 64, 2.5], speed=.08)], player=dict(at=[2.5, 64, 2.5],
        script=[dict(say="Agent, make a crafting table")])), None, None),
    "cornered by a zombie": (dict(stock=dict(stone_pickaxe=1), blocks=wall([(x, z) for x in range(-2, 5) for z in (-2, 2)] + [(-2, z) for z in range(-1, 2)]),
        mobs=[dict(name="zombie", at=[6.5, 64, .5])], player=dict(at=[3.5, 64, 10.5], script=[dict(COME, replies=2)])),
        ["danger", "safe", "coming", "arrived"], True),
    "cornered and losing": (dict(health=12, blocks=wall([(x, z) for x in range(-2, 5) for z in (-2, 2)] + [(-2, z) for z in range(-1, 2)]),
        mobs=[dict(name="zombie", at=[6.5, 64, .5], health=80, hurts=4, steady=True)], player=dict(at=[3.5, 64, 10.5])), ["danger", "leaving"], False),
    "killed by surprise": (dict(health=7, mobs=[dict(name="zombie", at=[1.8, 64, .5], hurts=4)],
        player=dict(at=[3.5, 64, 10.5])), None, None),
    "takes on a lone zombie": (dict(stock=dict(stone_sword=1), mobs=[dict(name="zombie", at=[7.5, 64, .5])], player=dict(at=[-20.5, 64, .5],
        script=[dict(COME, replies=2)])), ["fighting", "safe", "coming", "arrived"], True),
    "runs from two zombies": (dict(stock=dict(stone_sword=1), mobs=[dict(name="zombie", at=[7.5, 64, z], speed=.05) for z in (-1.5, 2.5)],
        player=dict(at=[-20.5, 64, .5], script=[dict(COME, replies=2)])), ["danger", "safe", "coming", "arrived"], True),
    "gives up on a zombie behind a wall": (dict(stock=dict(stone_sword=1), blocks=wall([(x, z) for x in range(4, 9) for z in range(-2, 3)
        if x in (4, 8) or z in (-2, 2)], 2), mobs=[dict(name="zombie", at=[6.5, 64, .5])], player=dict(at=[-20.5, 64, .5],
        script=[dict(COME, replies=2)])), None, True),
    "calm spider by day": (dict(mobs=[dict(name="spider", at=[6.5, 64, 5.5], hurts=0, speed=0)], player=dict(at=[14.5, 64, .5],
        script=[COME])), ["coming", "arrived"], True),
    "a storm by day": (dict(player=dict(at=[25.5, 64, .5], script=[COME, dict(after=6, storm=True), dict(replies=3, wait=100, storm=False)])),
        ["coming", "storm", "sealed", "cleared", "coming", "arrived"], True),
    "sleeps through a storm": (dict(stock=dict(white_bed=1), holds="white_bed", player=dict(at=[25.5, 64, .5], script=[COME, dict(after=6, storm=True)])),
        ["coming", "storm", "bedtime", "rested", "coming", "arrived"], True),
    "sleeps at night": (dict(stock=dict(white_bed=1), holds="white_bed", player=dict(at=[25.5, 64, .5], script=[COME, dict(after=6, time=13000)])),
        ["coming", "dusk", "bedtime", "rested", "coming", "arrived"], True),
    "someone else stays up": (dict(stock=dict(white_bed=1), holds="white_bed", awake=True, player=dict(at=[25.5, 64, .5], script=[COME, dict(after=6, storm=True),
        dict(replies=4, wait=100, storm=False)])), ["coming", "storm", "bedtime", "sealed", "cleared", "coming", "arrived"], True),
    "sent to bed during a storm": (dict(stock=dict(white_bed=1), holds="white_bed", awake=True, orders=2, seconds=60, player=dict(at=[2.5, 64, .5], script=[dict(storm=True, wait=20),
        dict(say="Agent, go to sleep if you can", replies=3, wait=60), dict(replies=6, wait=60, storm=False), dict(COME, replies=7)])),
        ["storm", "bedtime", "sealed", "storm", "bedtime", "sealed", "cleared", "arrived"], None),
    "a second storm soon after": (dict(stock=dict(white_bed=1), holds="white_bed", awake=True, player=dict(at=[2.5, 64, .5], script=[dict(storm=True, wait=20),
        dict(replies=3, wait=60, storm=False), dict(replies=4, wait=600, storm=True), dict(replies=7, wait=60, storm=False), dict(COME, replies=8)])),
        ["storm", "bedtime", "sealed", "cleared", "storm", "bedtime", "sealed", "cleared", "arrived"], None),
    "sent to bed by day": (dict(stock=dict(white_bed=1), holds="white_bed", player=dict(at=[2.5, 64, .5], script=[dict(say="Agent, go to bed")])), ["wakeful"], None),
    "a storm in the middle of a field": (dict(storm=True, stock=dict(dirt=16), holds="dirt", start=[.5, 64, .5], blocks={f"{x},63,{z}": "farmland" for x in range(-8, 9) for z in range(-8, 9)}
        | {f"{x},64,{z}": "pumpkin_stem:3" for x in range(-8, 9) for z in range(-8, 9) if (x+z) % 2 and (x, z) != (0, 0)},
        player=dict(at=[14.5, 64, .5], script=[dict(replies=2, wait=150, storm=False), dict(COME, replies=3)])), ["storm", "sealed", "cleared", "coming", "arrived"], None),
    # Against a furnace he would open it instead of placing the block, and then he can take nothing in hand any more.
    "signs in dead after an earlier session": (dict(dead=True, player=dict(at=[8.5, 64, .5], script=[COME])), ["coming", "arrived"], True),
    # It would blow up as soon as he opens the shelter.
    "a creeper outside when the storm is over": (dict(most_logins=1, storm=True, seconds=90, stock=dict(dirt=16), holds="dirt", start=[.5, 64, .5], player=dict(at=[14.5, 64, .5], script=[dict(replies=2, wait=100, storm=False, mob=dict(name="creeper", at=[3.5, 64, .5], speed=0)),
        dict(told=["There's a creeper right outside", 1], wait=200, vanish="creeper"), dict(COME, replies=3)])), ["storm", "sealed", "cleared", "besieged", "tomorrow", "coming", "arrived"], True),
    "a storm beside the furnace": (dict(storm=True, stock=dict(dirt=16), holds="dirt", start=[.5, 64, .5], blocks={"0,64,-1": "furnace"},
        player=dict(at=[14.5, 64, .5], script=[dict(replies=2, wait=150, storm=False), dict(COME, replies=3)])), ["storm", "sealed", "cleared", "coming", "arrived"], True),
    "phantoms in a storm": (dict(storm=True, mobs=[dict(name="phantom", at=[4.5, 74, .5], speed=.3, hurts=2)], player=dict(at=[8.5, 64, .5],
        script=[dict(replies=2, wait=150, storm=False), dict(COME, replies=3)])), ["storm", "sealed", "cleared", "coming", "arrived"], True),
    "a creeper and nowhere to go": (dict(stock=dict(iron_sword=1), blocks=wall([(x, z) for x in range(-2, 5) for z in (-2, 2)] + [(-2, z) for z in range(-1, 2)]),
        mobs=[dict(name="creeper", at=[5.5, 64, .5], speed=.08)], player=dict(at=[3.5, 64, 10.5], script=[dict(COME, replies=2)])), None, None),
    "night in a shelter": (dict(player=dict(at=[25.5, 64, .5], script=[COME, dict(after=6, time=12100),
        dict(replies=3, wait=100, time=1000)])), ["coming", "dusk", "hidden", "morning", "coming", "arrived"], True),
    "night during work": (dict(MEADOW, player=dict(at=[2.5, 64, 2.5], script=[dict(say="Agent, make a stone pickaxe"),
        dict(replies=1, wait=150, time=12100), dict(replies=3, wait=100, time=1000)])),
        ["Caesar needs", "dusk", "hidden", "morning", "made"], None),
    "night behind his own blocks": (dict(stock=dict(dirt=16), untouched=True, player=dict(at=[25.5, 64, .5], script=[COME, dict(after=6, time=12100),
        dict(replies=3, wait=100, time=1000)])), ["coming", "dusk", "hidden", "morning", "coming", "arrived"], True),
    "a zombie outside his shelter": (dict(time=12500, stock=dict(dirt=16), untouched="blocks", mobs=[dict(name="zombie", at=[20.5, 64, .5], speed=.1, hurts=3)], player=dict(at=[9.5, 64, .5],
        script=[dict(COME, replies=2), dict(replies=3, wait=400, gone=True), dict(replies=3, wait=100, time=1000)])), None, None),
    # Goals of his own. In all other scenarios he has none.
    "his own goal: iron armor": (dict(orders=2, seconds=120, aims=["armor"], policy=dict(ALERT, initiative=dict(idle_seconds=2, priority=["tidy"])), blocks={"3,64,3": "crafting_table"}, stock=dict(iron_sword=1),
        containers={"-3,64,-3": dict(iron_ingot=24, iron_boots=1, oak_log=4, bread=5)}, player=farmhand(), says="I reached my goal: get iron armor and a sword"), None, None),
    "his own goal: diamond gear": (dict(orders=2, seconds=150, aims=["diamond"], policy=dict(ALERT, initiative=dict(idle_seconds=2, priority=["tidy"])), blocks={"3,64,3": "crafting_table"}, stock=dict(iron_sword=1, iron_chestplate=1, iron_helmet=1),
        containers={"-3,64,-3": dict(diamond=53, stick=16, bread=5)}, player=farmhand(), says="I reached my goal: get diamond gear"), None, None),
    "saves for the pickaxe before the sword": (dict(orders=2, seconds=40, aims=["diamond"], policy=dict(ALERT, initiative=dict(idle_seconds=2, priority=["tidy"])), unsaid="goal", cut=True,
        containers={"-3,64,-3": dict(diamond=11, stick=16, bread=5)}, stock=dict(iron_sword=1), player=farmhand(), later=[dict(COME)]), None, None),
    "his own goal: only a diamond sword": (dict(orders=2, seconds=90, aims=["diamond"], policy=dict(ALERT, initiative=dict(idle_seconds=2, priority=["tidy"]), goals=dict(gear=["diamond_sword"])), blocks={"3,64,3": "crafting_table"}, stock=dict(iron_sword=1),
        containers={"-3,64,-3": dict(diamond=8, stick=8, bread=5)}, player=farmhand(), says="I reached my goal: get diamond gear"), None, None),
    "his own goal waits when there are no diamonds": (dict(orders=2, seconds=40, aims=["diamond"], policy=dict(ALERT, initiative=dict(idle_seconds=2, priority=["tidy"])), unsaid="goal", cut=True,
        containers={"-3,64,-3": dict(diamond=7, stick=16, bread=5)}, stock=dict(iron_sword=1), player=farmhand(), later=[dict(COME)]), None, None),
    "his own goal waits when there is no iron": (dict(orders=2, seconds=40, aims=["armor"], policy=dict(ALERT, initiative=dict(idle_seconds=2, priority=["tidy"])), unsaid="goal", cut=True,
        containers={"-3,64,-3": dict(oak_log=4, bread=5)}, stock=dict(iron_sword=1), player=farmhand(), later=[dict(COME)]), None, None),
    "his own goal: chests in place of those lost": (dict(orders=4, seconds=150, aims=["chests"], policy=dict(ALERT, initiative=dict(idle_seconds=2, priority=["tidy"]), goals=dict(chores=0)), stock=dict(iron_sword=1, crafting_table=1),
        containers={"-3,64,-3": dict(oak_log=24, bread=5), "3,64,-3": dict(dirt=9)}, says="I reached my goal: replace the chests we lost",
        player=dict(FARMER, script=[dict(say="Agent, this is home"), dict(say="Agent, take stock", replies=1), dict(replies=3, wait=20, blown=["3,64,-3"], say="Agent, take stock")])), None, None),
    "his own goal: new land": (dict(orders=2, seconds=170, aims=["discover"], policy=dict(ALERT, initiative=dict(idle_seconds=2, priority=["tidy"]), goals=dict(chores=0, land=4)), stock=dict(iron_sword=1, bread=9),
        containers={"-3,64,-3": dict(bread=5)}, player=farmhand(), says="I reached my goal: I saw"), None, None),
    "tells what he has chosen to do": (dict(orders=2, seconds=120, aims=["armor"], policy=dict(ALERT, initiative=dict(idle_seconds=2, priority=["tidy"])), blocks={"3,64,3": "crafting_table"}, stock=dict(iron_sword=1),
        containers={"-3,64,-3": dict(iron_ingot=24, oak_log=4, bread=5)}, player=dict(FARMER, script=[dict(say="Agent, this is home"), dict(told=["set myself a goal", 1], say="Agent, what are you doing?")]),
        says="Nobody gave me an order, so I chose to get iron armor and a sword."), None, None),
    "lets his goal go when told": (dict(orders=2, seconds=60, aims=["armor"], policy=dict(ALERT, initiative=dict(idle_seconds=2, priority=["tidy"])), blocks={"3,64,3": "crafting_table"}, stock=dict(iron_sword=1), unsaid="I reached my goal",
        containers={"-3,64,-3": dict(iron_ingot=24, oak_log=4, bread=5)}, player=dict(FARMER, script=[dict(say="Agent, this is home"), dict(told=["set myself a goal", 1], say="Agent, forget your goal")]),
        says="I'll let that goal go"), None, None),
    "an order goes before his goal": (dict(orders=3, seconds=120, aims=["armor"], policy=dict(ALERT, initiative=dict(idle_seconds=2, priority=["tidy"])), blocks={"3,64,3": "crafting_table"}, stock=dict(iron_sword=1),
        containers={"-3,64,-3": dict(iron_ingot=24, oak_log=4, bread=5)}, player=dict(FARMER, script=[dict(say="Agent, this is home"), dict(told=["set myself a goal", 1], say="Agent, make 4 torches"), ]), says="torch"), None, None),
    # Eve chooses to look around, with explorers and files of her own.
    "Eve explores by herself": (dict(orders=2, seconds=60, policy=merge(resolve(DEFAULT.version, agent="eve").policy, dict(ALERT, requests=dict(name="Agent"))),
        containers={"-3,64,-3": dict(stone_pickaxe=1, bread=5)}, stock=dict(stone_pickaxe=1, iron_sword=1, bread=4), player=farmhand(("stop", 6))), "eve", None),
    "his own trip is no order": (dict(orders=3, seconds=60, policy=dict(ALERT, initiative=dict(idle_seconds=5, priority=["explore"]), expedition=dict(actions=12), campaign=dict(idle_seconds=1, retry_seconds=1)),
        containers={"-3,64,-3": dict(stone_pickaxe=1, bread=5)}, stock=dict(stone_pickaxe=1, iron_sword=1, bread=4), player=dict(FARMER, script=[dict(say="Agent, this is home"), dict(told=["enough for one go", 1], wait=30000, say="Agent, where are you?")]), says="That's enough for one go", unsaid="Back to work"), "back_home", None),
    "has explored enough": (dict(orders=2, seconds=100, policy=dict(ALERT, timing=dict(least=.05, work=dict(explore=dict(minutes=.1))), initiative=dict(idle_seconds=5, priority=["explore"])),
        containers={"-3,64,-3": dict(stone_pickaxe=1, bread=5)}, stock=dict(stone_pickaxe=1, iron_sword=1, bread=4), player=farmhand(), says="enough exploring for now"), "back_home", None),
    "signed out inside his blocks": (dict(time=12500, stock=dict(dirt=16), untouched=True, player=dict(at=[9.5, 64, .5], script=[]), seconds=20, cut=True,
        later=[dict(wait=60, time=1000), dict(COME, wait=300)]), None, True),
    "his blocks on uneven ground": (dict(time=12500, stock=dict(cobblestone=6, dirt=6, stone_pickaxe=1), blocks={"1,64,0": "short_grass", "-1,64,0": "oak_log", "0,64,-1": "torch"},
        player=dict(at=[9.5, 64, .5], script=[dict(replies=2, wait=100, time=1000), dict(COME, replies=3)])), ["dusk", "hidden", "morning", "coming", "arrived"], True),
    "shelter beside a hill": (dict(time=12500, blocks={"-1,64,-2": "furnace"}, terraces=[
        dict(axis="x", rise=1, **{"from": x}) for x in range(3, 9)], player=dict(at=[-9.5, 64, .5], script=[
        dict(replies=2, wait=50, time=1000), dict(COME, replies=3)])), ["dusk", "hidden", "morning", "coming", "arrived"], True),
    "called at night": (dict(time=12500, mobs=[dict(name="zombie", at=[20.5, 64, .5])], player=dict(at=[9.5, 64, .5], script=[
        dict(COME, replies=2), dict(replies=3, wait=100, gone=True), dict(replies=3, wait=100, time=1000)])),
        None, None),
    "walks off the sand to dig in": (dict(time=12500, blocks=pool(range(-9, 10), range(-9, 10), "sand"),
        player=dict(at=[8.5, 64, .5], script=[dict(replies=2, wait=100, time=1000), dict(COME, replies=3)])), ["dusk", "hidden", "morning", "coming", "arrived"], True),
    "no ground to dig into": (dict(time=12500, blocks=pool(range(-45, 46), range(-45, 46), "sand"),
        player=dict(at=[8.5, 64, .5], script=[dict(COME, replies=2)])), ["dusk", "exposed", "coming", "arrived"], True),
    "home and back": (dict(orders=3, player=dict(at=[6.5, 64, 6.5], script=[dict(say="Agent, this is home"),
        dict(replies=1, to=[24.5, 64, -20.5]), dict(COME, wait=5), dict(say="Agent, go home", replies=3)])),
        ["settled", "coming", "arrived", "homeward", "homecoming"], None),
    "no home yet": (dict(player=dict(at=[2.5, 64, 2.5], script=[dict(say="Agent, go home")])), ["homeless"], None),
    "sand for the home chest": (dict(orders=2, blocks=pool(range(14, 20), range(-3, 4), "sand"), containers={"-3,64,2": {}},
        player=dict(at=[2.5, 64, .5], script=[dict(say="Agent, this is home"), dict(say="Agent, get three sand", replies=1)]),
        chest={"-3,64,2": dict(sand=3)}), ["settled", "getting", "delivered"], None),
    "sand out of sight": (dict(blocks=pool(range(24, 32), range(-3, 4), "sand"), player=dict(at=[2.5, 64, .5], script=[
        dict(say="Agent, get two sand")])), ["getting", "holding"], None),
    "wood for the home chest": (dict(MEADOW, orders=2, stock=dict(oak_log=1), containers={"-3,64,2": dict(beef=1)},
        player=dict(at=[2.5, 64, 2.5], script=[dict(say="Agent, this is home"), dict(say="Agent, get two logs", replies=1)]),
        chest={"-3,64,2": dict(beef=1, oak_log=2)}), ["settled", "getting", "delivered"], None),
    "cobblestone with nothing in hand": (dict(MEADOW, player=dict(at=[2.5, 64, 2.5], script=[
        dict(say="Agent, get two cobblestone")])), ["getting", "holding"], None),
    "no sand anywhere": (dict(policy=NEARBY, player=dict(at=[2.5, 64, .5], script=[dict(say="Agent, get sand")])), ["getting", "searching*", "nowhere"], None),
    "full chest at home": (dict(orders=2, full=True, blocks=pool(range(5, 9), range(-3, 4), "sand"), containers={"-3,64,2": dict(dirt=64)},
        player=dict(at=[2.5, 64, .5], script=[dict(say="Agent, this is home"), dict(say="Agent, get sand", replies=1)])),
        ["settled", "getting", "chestless"], None),
    "night during an errand": (dict(orders=2, blocks=pool(range(14, 20), range(-3, 4), "sand"), containers={"-3,64,2": {}},
        player=dict(at=[2.5, 64, .5], script=[dict(say="Agent, this is home"), dict(say="Agent, get three sand", replies=1),
        dict(replies=2, wait=130, time=12100), dict(replies=4, wait=50, time=1000)]), chest={"-3,64,2": dict(sand=3)}),
        ["settled", "getting", "dusk", "hidden", "morning", "delivered"], None),
    "sand seen before": (dict(orders=3, start=[40.5, 64, .5], blocks=pool(range(42, 48), range(-3, 4), "sand"),
        player=dict(at=[38.5, 64, .5], script=[dict(say="Agent, get sand"), dict(replies=2, to=[.5, 64, .5]), dict(COME, wait=5),
        dict(say="Agent, get sand", replies=4)])), ["getting", "holding", "coming", "arrived", "getting", "holding"], None),
    "bed from sheep in sight": (dict(MEADOW, animals=[dict(at=[x+.5, 64, 12.5]) for x in (-3, 0, 5)], player=dict(
        at=[2.5, 64, 2.5], script=[dict(say="Agent, make a bed")]), holds="white_bed"), None, None),
    "bed from the home chest": (dict(orders=2, containers={"-3,64,2": dict(white_wool=2, black_wool=3, oak_log=5)},
        player=dict(at=[2.5, 64, .5], script=[dict(say="Agent, this is home"), dict(say="Caesar, make a bed", replies=1)]),
        chest={"-3,64,2": dict(white_wool=2, oak_log=3)}, holds="black_bed"),
        ["settled", "Hermione counting", "Caesar supplied", "withdrew", "made"], None),
    "wool goes back before the count": (dict(MEADOW, orders=2, stock=dict(white_wool=1), containers={"-3,64,2": dict(white_wool=2)},
        player=dict(at=[2.5, 64, 2.5], script=[dict(say="Agent, this is home"), dict(say="Agent, make a bed", replies=1)]),
        chest={"-3,64,2": {}}, holds="white_bed"),
        ["settled", "Caesar return", "returned", "Caesar needs", "withdrew", "made"], None),
    "planks go back and logs stay": (dict(orders=2, stock=dict(oak_planks=70, oak_log=2, beef=1), containers={"-3,64,2": {}},
        player=dict(at=[2.5, 64, .5], script=[dict(say="Agent, this is home"), dict(say="Agent, what do we have", replies=1)]),
        chest={"-3,64,2": dict(oak_planks=70)}), ["settled", "Caesar return", "returned", "Hermione counting", "Hermione owned"], None),
    "logs go back when planks are short": (dict(orders=2, stock=dict(oak_planks=2, oak_log=2), containers={"-3,64,2": {}},
        player=dict(at=[2.5, 64, .5], script=[dict(say="Agent, this is home"), dict(say="Agent, what do we have", replies=1)]),
        chest={"-3,64,2": dict(oak_planks=2, oak_log=2)}), ["settled", "Caesar return", "returned", "Hermione counting", "Hermione owned"], None),
    "wool back into a full chest": (dict(orders=2, full=True, stock=dict(white_wool=1), containers={"-3,64,2": dict(dirt=64)},
        player=dict(at=[2.5, 64, .5], script=[dict(say="Agent, this is home"), dict(say="Hermione, what do we have?", replies=1)])),
        ["settled", "Caesar return", "Hermione counting", "Hermione owned"], None),
    "what do we have": (dict(orders=2, containers={"-3,64,2": dict(beef=2)}, stock=dict(oak_log=1), player=dict(at=[2.5, 64, .5],
        script=[dict(say="Agent, this is home"), dict(say="Hermione, what do we have?", replies=1)])),
        ["settled", "Caesar return", "returned", "Hermione counting", "Hermione owned"], None),
    "sheep beyond the horizon": (dict(MEADOW, orders=2, seconds=100, animals=[dict(at=[x+.5, 64, -80.5], color=15) for x in (-3, 0, 5)],
        policy=dict(expedition=dict(local=[32], step=60)), player=dict(at=[2.5, 64, 2.5], script=[dict(say="Agent, this is home"),
        dict(say="Agent, make a bed", replies=1)]), holds="black_bed"), None, None),
    "sheep on a local ring": (dict(MEADOW, orders=2, seconds=100, animals=[dict(at=[x+.5, 64, -58.5]) for x in (-3, 0, 5)],
        player=dict(at=[2.5, 64, 2.5], script=[dict(say="Agent, this is home"), dict(say="Agent, make a bed", replies=1)]),
        holds="white_bed"), None, None),
    "no sheep anywhere": (dict(policy=NEARBY, player=dict(at=[2.5, 64, .5], script=[dict(say="Agent, get wool")])),
        ["getting", "searching*", "nowhere"], None),
    "a long search pauses and goes on": (dict(orders=2, policy=dict(NEARBY, expedition=dict(NEARBY["expedition"], step=40, actions=45)),
        player=dict(at=[2.5, 64, .5], script=[dict(say="Agent, get wool"), dict(say="Agent, get wool", replies=4)])),
        ["getting", "searching*", "weary", "getting", "searching*", "weary"], None),
    "a search goes on after a restart": (dict(orders=2, seconds=100, policy=dict(NEARBY, expedition=dict(NEARBY["expedition"], step=40, actions=45)),
        player=dict(at=[2.5, 64, .5], script=[dict(say="Agent, this is home"), dict(say="Agent, get wool", replies=1)]),
        later=[dict(say="Agent, get wool")]), ["settled", "getting", "searching*", "weary", "getting", "searching*", "weary"], None),
    "a sheep in a tree": (dict(animals=[dict(at=[12.5, 67, .5])], blocks={f"{x},{y},{z}": "oak_leaves" for x in range(11, 14)
        for z in range(-1, 2) for y in (65, 66)}, player=dict(at=[2.5, 64, .5], script=[dict(say="Agent, get wool")]),
        holds="white_wool"), None, None),
    "a sword before the hunt": (dict(stock=dict(cobblestone=2, stick=1, crafting_table=1, stone_pickaxe=1), animals=[dict(at=[12.5, 64, .5])],
        player=dict(at=[2.5, 64, .5], script=[dict(say="Agent, get wool")]), holds="stone_sword"), ["getting", "arming", "holding"], None),
    "sheep seen before": (dict(orders=3, animals=[dict(at=[62.5, 64, .5]), dict(at=[63.5, 64, 2.5])], player=dict(at=[44.5, 64, .5],
        script=[COME, dict(replies=2, to=[.5, 64, .5]), dict(COME, wait=5), dict(say="Agent, get wool", replies=4)])),
        ["coming", "arrived", "coming", "arrived", "getting", "holding"], None),
    "stop a hunt": (dict(animals=[dict(at=[20.5, 64, .5])], player=dict(at=[2.5, 64, .5], script=[
        dict(say="Agent, get two wool"), dict(say="Agent, stop", after=4)])), ["getting", "stopped"], None),
    "night during a bed": (dict(MEADOW, animals=[dict(at=[x+.5, 64, 22.5]) for x in (-3, 0, 5)], player=dict(at=[2.5, 64, 2.5],
        script=[dict(say="Agent, make a bed"), dict(after=8, time=12100), dict(replies=3, wait=50, time=1000)]), holds="white_bed"),
        None, None),
    "sheep in a pen are left alone": (dict(policy=NEARBY, animals=[dict(at=[9.5, 64, .5])], blocks={
        f"{x},64,{z}": "oak_fence" for x in range(7, 13) for z in range(-2, 4) if x in (7, 12) or z in (-2, 3)},
        player=dict(at=[2.5, 64, .5], script=[dict(say="Agent, get wool")])), ["getting", "searching*", "nowhere"], None),
    "stop an errand": (dict(blocks=pool(range(14, 20), range(-3, 4), "sand"), player=dict(at=[2.5, 64, .5], script=[
        dict(say="Agent, get three sand"), dict(say="Agent, stop", after=5)])), ["getting", "stopped"], None),
    # A creeper comes in between, and "too dangerous" says nothing about the tool. He tries again soon.
    "tries again after a creeper came in between": (dict(orders=4, seconds=60, holds="stone_pickaxe", containers={"-3,64,-3": dict(iron_ingot=2, oak_log=3, bread=9, torch=20, stone_pickaxe=1, stone_axe=1)},
        policy=dict(ALERT, expedition=dict(interruptions=1), initiative=dict(idle_seconds=3, every_minutes=0, rest_minutes=45, priority=["make", "tool"])),
        player=dict(FARMER, script=[dict(say="Agent, this is home"), dict(say="Agent, take stock", replies=1),
            dict(told=["Make one", 1], mob=dict(name="creeper", at=[5.5, 64, -3.5], speed=0)), dict(told=["too dangerous", 1], wait=60, vanish="creeper")]),
        says="It's too dangerous here"), None, None),
    "make an iron sword": (dict(MEADOW, seconds=100, blocks=ORE, player=dict(at=[2.5, 64, 2.5], script=[
        dict(say="Agent, make an iron sword")]), holds="iron_sword"), None, None),
    "iron sword from the home chest": (dict(MEADOW, orders=2, containers={"-3,64,2": dict(iron_ingot=2, stick=1, oak_log=2)}, player=dict(
        at=[2.5, 64, .5], script=[dict(say="Agent, this is home"), dict(say="Caesar, make an iron sword", replies=1)]), holds="iron_sword"),
        ["settled", "Hermione counting", "Caesar supplied", "withdrew", "made"], None),
    "a log left in the furnace": (dict(MEADOW, orders=2, containers={"-3,64,2": dict(raw_iron=2, stick=1, oak_planks=2)}, blocks={"3,64,-3": "furnace"},
        furnace=dict(fuel=dict(name="spruce_log", count=1)), player=dict(at=[2.5, 64, .5], script=[dict(say="Agent, this is home"),
        dict(say="Caesar, make an iron sword", replies=1)]), holds="iron_sword"), None, None),
    "iron put in the chest during another order": (dict(MEADOW, orders=2, seconds=100, containers={"-3,64,2": dict(iron_ingot=1, stick=1, oak_log=2)},
        policy=dict(expedition=dict(NEARBY["expedition"], step=60)), player=dict(at=[2.5, 64, .5], script=[dict(say="Agent, this is home"),
        dict(say="Agent, get wool", replies=1), dict(put=dict(iron_ingot=3), replies=3, wait=80), dict(say="Magellan, there are iron ingots in the chest"),
        dict(say="Agent, stop", replies=6)])), ["settled", "getting", "searching*", "checking", "Hermione counting", "searching*", "stopped"], None),
    "Caesar lets him go further with iron": (dict(sea=[[-150, 150, -90, 90]], policy=dict(chart=dict(view=3, reach=24), ranges=dict(steps=dict(explore=[dict(far=96, tier="iron")]))), seconds=100,
        stock=dict(iron_pickaxe=1, iron_sword=1, iron_chestplate=1), player=dict(at=[2.5, 64, .5], script=[dict(say="Agent, explore")])), "wider", None),
    "Caesar keeps him close without iron": (dict(sea=[[-150, 150, -90, 90]], policy=dict(chart=dict(view=3, reach=24), ranges=dict(steps=dict(explore=[dict(far=96, tier="iron")]))), seconds=100,
        stock=dict(stone_pickaxe=1), player=dict(at=[2.5, 64, .5], script=[dict(say="Agent, explore")])), "close", None),
    "new settings without a restart": (dict(settings=dict(requests=dict(replies=dict(arrived="Present."))), orders=2, seconds=60,
        player=dict(at=[8.5, 64, .5], script=[COME, dict(replies=3, say="Agent, come here")])), "settings", None),
    "explores again when Caesar lets him go further": (dict(sea=[[-150, 150, -90, 90]], after="charted everything", settings=dict(ranges=dict(steps=dict(explore=[dict(far=96, tier="iron")]))), orders=3, seconds=140,
        policy=merge(resolve(DEFAULT.version, agent="eve").policy, dict(chart=dict(view=3, reach=24, out=32), farm=dict(search=0), initiative=dict(idle_seconds=2, priority=["explore"]), ranges=dict(steps=dict(explore=[])), requests=dict(name="Agent"))),
        stock=dict(iron_pickaxe=1, iron_sword=1, iron_chestplate=1), player=dict(at=[2.5, 64, .5], script=[dict(say="Agent, this is home"), dict(say="Agent, explore", replies=1)])), "again", None),
    "settings with a mistake": (dict(settings=False, orders=2, seconds=60, player=dict(at=[8.5, 64, .5], script=[COME, dict(replies=3, say="Agent, come here")])), "settings_bad", None),
    "a lone island": (dict(sea=[[-26, 30, -22, 18]], policy=ISLAND, seconds=100, player=dict(at=[2.5, 64, .5],
        script=[dict(say="Magellan, chart the island")])), ["Caesar charted", "sailing*", "Caesar beyond"], None),
    "is not sent out again when all is charted": (dict(sea=[[-26, 30, -22, 18]], orders=3, seconds=100, containers={"-3,64,-3": dict(stone_pickaxe=1, bread=5)}, stock=dict(stone_pickaxe=1, iron_sword=1, bread=4),
        policy=merge(resolve(DEFAULT.version, agent="eve").policy, dict(farm=dict(search=0), initiative=dict(idle_seconds=1), chart=ISLAND["chart"], requests=dict(name="Agent"))), shuns=["We do not know all the land yet"],
        player=dict(FARMER, script=[dict(say="Agent, this is home"), dict(say="Agent, explore", replies=1), dict(told=["everything I can reach", 1], wait=30000, say="Agent, take stock")])),
        None, None),
    "does not explore on an empty stomach": (dict(sea=[[-26, 30, -22, 18]], policy=ISLAND, seconds=60, orders=2, food=12,
        player=farmhand(("chart the island", 1)), says="I need food before I go exploring", shuns=["This land is charted"]), None, None),
    "only the side asked for": (dict(sea=[[-26, 30, -22, 18]], policy=ISLAND, seconds=100, player=dict(at=[2.5, 64, .5],
        script=[dict(say="Agent, explore the east")])), ["Columbus sailing", "turning", "Columbus charted_side"], None),
    "land across the water": (dict(sea=[[-26, 30, -22, 18], [74, 100, -10, 14]], policy=ISLAND, orders=2, seconds=100, player=dict(at=[2.5, 64, .5],
        script=[dict(say="Agent, this is home"), dict(say="Agent, explore", replies=1)])), "landfall", None),
    "swims home hungry": (dict(sea=[[-26, 30, -22, 18], [74, 100, -10, 14]], policy=dict(ISLAND, food=dict(eat_below=6)), orders=3, seconds=100, player=dict(at=[2.5, 64, .5],
        script=[dict(say="Agent, this is home"), dict(say="Agent, explore", replies=1), dict(told=["Land! I'll look around here", 1], food=10, say="Agent, stop"),
                dict(told=["Stopping here", 1], say="Agent, go home")]), says="I'm home", shuns=["I need food and rest"]), None, None),
    "says what was in a chest that is gone": (dict(orders=3, seconds=60, policy=ALERT, containers={"-3,64,-3": dict(egg=3), "3,64,-3": dict(iron_ingot=9, bread=2)},
        player=dict(FARMER, script=[dict(say="Agent, this is home"), dict(say="Agent, take stock", replies=1), dict(told=["We have", 1], wait=60, blown=["3,64,-3"], say="Agent, get food")]),
        says="Our chest at 3 64 -3 is gone. It held 9 iron ingot, 2 bread"), None, None),
    "over a frozen lake": (dict(blocks={f"{x},63,{z}": "ice" for x in range(4, 26) for z in range(-45, 46)}, player=dict(at=[30.5, 64, .5],
        script=[dict(say="Agent, come here")])), ["coming", "arrived"], True),
    "harvests the wheat": (dict(orders=2, seconds=110, containers={"-3,64,-3": {}}, regrown=64, blocks=plot(lambda x, z: "wheat:7"),
        player=farmhand(("harvest the wheat", 1))), ["settled", "farming", "farmed", "returned"], None),
    "cuts only what is ripe": (dict(orders=2, seconds=60, containers={"-3,64,-3": {}}, blocks=plot(lambda x, z: "wheat:7" if (x+z) % 4 == 0 else "wheat:4"),
        player=farmhand(("work on the wheat farm", 1))), ["settled", "farming", "farmed", "returned"], None),
    "wheat that is not ripe": (dict(orders=2, containers={"-3,64,-3": {}}, blocks=plot(lambda x, z: "wheat:5"), chest={"-3,64,-3": {}},
        player=farmhand(("harvest the wheat", 1))), ["settled", "farming", "unripe"], None),
    "lays out a field for beets": (dict(orders=3, seconds=110, containers={"-3,64,-3": dict(beetroot_seeds=3, wheat_seeds=9, bucket=1, stick=2, oak_planks=6)},
        blocks=POND | plot(lambda x, z: "wheat:3" if (x, z) != (6, 0) else None), player=farmhand(("take stock", 1), ("create a plot for beets", 3)), planted="beetroots:0"),
        ["settled", "Hermione counting", "Hermione owned", "farming", "withdrew", "withdrew", "laying", "laid", "farmed"], None),
    "keeps wheat out of the beets": (dict(orders=4, seconds=110, containers={"-3,64,-3": dict(beetroot_seeds=3, wheat_seeds=30, bucket=1, wooden_hoe=1)},
        blocks=POND | plot(lambda x, z: "wheat:3" if (x, z) != (6, 0) else None), player=farmhand(("take stock", 1), ("make a beet farm", 3), ("work on the wheat farm", 8)), wheat=1),
        ["settled", "Hermione counting", "Hermione owned", "farming", "withdrew", "laying", "laid", "farmed", "farming", "withdrew", "farmed"], None),
    "clears wheat out of the beets": (dict(orders=6, seconds=110, containers={"-3,64,-3": dict(beetroot_seeds=3, wheat_seeds=30, bucket=1, wooden_hoe=1)}, there=["beetroots:0", -9, 1, .1],
        blocks=POND | plot(lambda x, z: "wheat:3"), player=dict(FARMER, script=[dict(say="Agent, this is home"), dict(say="Agent, take stock", replies=1), dict(say="Agent, make a beet farm", replies=3),
        dict(told=["Done with the beets", 1], put=dict(beetroot_seeds=2), lay={"-9,64,1": "wheat:7"}, say="Agent, take stock"), dict(told=["We have", 2], say="Agent, work on the wheat farm"),
        dict(told=["Done with the wheat", 1], say="Agent, work on the beets")])), None, None),
    "a field without water": (dict(orders=3, seconds=110, containers={"-3,64,-3": dict(beetroot_seeds=3, wooden_hoe=1)},
        blocks=plot(lambda x, z: "wheat:3"), player=farmhand(("take stock", 1), ("plant beets", 3)), planted="beetroots:0"),
        ["settled", "Hermione counting", "Hermione owned", "farming", "withdrew", "laying", "dry", "laid", "farmed"], None),
    "makes the beet field bigger with more seeds": (dict(orders=5, seconds=110, containers={"-3,64,-3": dict(beetroot_seeds=3, bucket=1, wooden_hoe=1)},
        blocks=POND | plot(lambda x, z: "wheat:3"), player=dict(FARMER, script=[dict(say="Agent, this is home"), dict(say="Agent, take stock", replies=1), dict(say="Agent, plant beets", replies=3),
        dict(say="Agent, take stock", replies=8, put=dict(beetroot_seeds=6)), dict(say="Agent, work on the beets", replies=10)]), planted="beetroots:0"),
        ["settled", "Hermione counting", "Hermione owned", "farming", "withdrew", "laying", "laid", "farmed", "Hermione counting", "Hermione owned", "farming", "withdrew", "laid", "farmed"], None),
    "notes places": (dict(orders=5, player=dict(at=[8.5, 64, .5], script=[dict(say="Hermione can you mark this location there is a spider spawner here."), dict(say="Hermione, where is the spider spawner?", replies=1),
        dict(say="Hermione, mark -73 62 -692 as a cave", replies=2), dict(say="Hermione, what places do you know?", replies=3), dict(say="Hermione, forget the cave", replies=5)])),
        ["Hermione noted", "Hermione marked", "Hermione noted", "Hermione marked", "Hermione marked", "Hermione unmarked"], None),
    "plants a bare field from the chest": (dict(orders=3, seconds=80, containers={"-3,64,-3": dict(wheat_seeds=8)}, chest={"-3,64,-3": {}},
        blocks=plot(lambda x, z: None), player=farmhand(("take stock", 1), ("work on the wheat farm", 3))),
        ["settled", "Hermione counting", "Hermione owned", "farming", "withdrew", "farmed"], None),
    "cuts the sugar cane": (dict(orders=2, seconds=60, containers={"-3,64,-3": {}}, blocks=CANE,
        player=farmhand(("work on the sugar cane farm", 1))), ["settled", "farming", "farmed", "returned"], None),
    "both farms": (dict(orders=2, seconds=80, containers={"-3,64,-3": {}}, blocks=CANE | plot(lambda x, z: "wheat:7" if x == 4 else "wheat:2"),
        player=farmhand(("work on the farm", 1))), ["settled", "farming", "farmed", "learned_plant", "farmed", "returned"], None),
    "the second round begins with what was left out": (dict(orders=3, seconds=100, policy=dict(expedition=dict(actions=16)), containers={"-3,64,-3": {}}, brews="sugar_cane",
        blocks=CANE | plot(lambda x, z: "wheat:7"), player=dict(FARMER, script=[dict(say="Agent, this is home"), dict(say="Agent, work on the farm", replies=1),
            dict(told=["in the chest", 1], wait=60, say="Agent, work on the farm")])), None, None),
    "no farm anywhere": (dict(orders=2, policy=dict(farm=dict(search=16)), player=farmhand(("harvest the wheat", 1))),
        ["settled", "farming", "fieldless"], None),
    "a farm he has to look for": (dict(orders=2, seconds=80, policy=dict(farm=dict(search=24)), containers={"-3,64,-3": {}},
        blocks={f"41,63,{z}": "farmland" for z in range(-2, 3)} | {f"41,64,{z}": "wheat:7" for z in range(-2, 3)},
        player=farmhand(("harvest the wheat", 1))), ["settled", "farming", "farmed", "returned"], None),
    "farming without a home": (dict(blocks=plot(lambda x, z: "wheat:7"), player=dict(FARMER, script=[dict(say="Agent, harvest the wheat")])), ["homeless"], None),
    "stop on the farm": (dict(orders=2, containers={"-3,64,-3": {}}, blocks=plot(lambda x, z: "wheat:7"), player=dict(FARMER, script=[
        dict(say="Agent, this is home"), dict(say="Agent, harvest the wheat", replies=1), dict(say="Agent, stop", replies=2, wait=200)])),
        ["settled", "farming", "stopped"], None),
    "a field framed with logs": (dict(orders=2, seconds=110, containers={"-3,64,-3": {}}, regrown=64, blocks=framed("oak_log"),
        player=farmhand(("harvest the wheat", 1))), ["settled", "farming", "farmed", "returned"], None),
    "a field framed with paths": (dict(orders=2, seconds=110, containers={"-3,64,-3": {}}, regrown=64, blocks=framed("dirt_path"),
        player=farmhand(("harvest the wheat", 1))), ["settled", "farming", "farmed", "returned"], None),
    "a field framed with all sorts of blocks": (dict(orders=2, seconds=110, containers={"-3,64,-3": {}}, regrown=64, blocks=framed("white_wool") | {
        f"3,63,{z}": name for z, name in enumerate(("glass", "redstone_ore", "white_glazed_terracotta", "hay_block"), -2)} | {f"2,64,{z}": "torch" for z in range(-6, 8)},
        player=farmhand(("harvest the wheat", 1))), ["settled", "farming", "learned_plant", "farmed", "returned"], None),
    "harvests the carrots": (dict(orders=2, seconds=60, containers={"-3,64,-3": {}}, blocks=plot(lambda x, z: "carrots:7" if x == 4 else "wheat:3"),
        player=farmhand(("harvest the carrots", 1))), ["settled", "farming", "farmed", "returned"], None),
    "bread from the field": (dict(orders=2, seconds=80, containers={"-3,64,-3": {}}, stock=dict(crafting_table=1), blocks=plot(lambda x, z: "wheat:7"),
        player=farmhand(("can you make me some bread?", 1)), holds="bread"), None, None),
    "bread from the chest": (dict(orders=2, seconds=60, containers={"-3,64,-3": dict(wheat=16)}, chest={"-3,64,-3": dict(wheat=13)}, stock=dict(crafting_table=1),
        player=farmhand(("make bread", 1)), holds="bread"), ["settled", "Hermione counting", "Caesar supplied", "withdrew", "made"], None),
    "bread without wheat": (dict(orders=2, policy=dict(farm=dict(search=16)), stock=dict(crafting_table=1), blocks=plot(lambda x, z: "wheat:3"),
        player=farmhand(("make bread", 1))), None, None),
    "two orders in one line": (dict(orders=3, seconds=110, containers={"-3,64,-3": {}}, stock=dict(crafting_table=1), blocks=plot(lambda x, z: "wheat:7" if x == 4 else "wheat:3"),
        player=farmhand(("harvest the wheat and then make bread", 1)), holds="bread"), None, None),
    "bakes bread by himself": (dict(orders=2, seconds=60, policy=ALERT, containers={"-3,64,-3": dict(oak_log=16, coal=8, wheat=7)}, stock=dict(stone_pickaxe=1, iron_sword=1, crafting_table=1),
        player=farmhand(), holds="bread"), ["settled", "Hermione counting", "Caesar idea_make", "Caesar supplied", "withdrew", "made"], None),
    "cooks his food": (dict(orders=2, seconds=60, containers={"-3,64,-3": dict(oak_planks=4)}, stock=dict(beef=3, mutton=1), blocks={"3,64,-3": "furnace"},
        player=farmhand(("cook your food", 1)), holds="cooked_beef"), None, None),
    "cooks the beef": (dict(orders=2, seconds=60, containers={"-3,64,-3": dict(oak_planks=4)}, stock=dict(beef=3), blocks={"3,64,-3": "furnace"},
        player=farmhand(("cook the beef", 1)), holds="cooked_beef"), None, None),
    "looks for seeds": (dict(orders=2, seconds=80, grass=3, containers={"-3,64,-3": {}}, player=farmhand(("look for seeds", 1))),
        ["settled", "getting", "learned_plant", "delivered"], None),
    "no grass for seeds": (dict(orders=2, seconds=60, policy=NEARBY, player=farmhand(("find some seeds", 1))), ["settled", "getting", "searching*", "nowhere"], None),
    "hoes what was trampled": (dict(orders=2, seconds=80, stock=dict(wooden_hoe=1, wheat_seeds=4), containers={"-3,64,-3": {}},
        blocks=plot(lambda x, z: "wheat:3") | {f"{x},{y},{z}": name for x, z in ((5, 0), (10, 2)) for y, name in ((63, "dirt"), (64, "air"))},
        player=farmhand(("harvest the wheat", 1)), planted="wheat:0"), ["settled", "farming", "mended", "farmed", "returned"], None),
    "hoes what only shows from inside the field": (dict(orders=2, seconds=110, stock=dict(wooden_hoe=1, wheat_seeds=4), containers={"-3,64,-3": {}},
        blocks=plot(lambda x, z: "wheat:7" if x > 8 else "wheat:3") | {"12,63,1": "dirt", "12,64,1": "air"} | {f"{x},{y},{z}": "stone" for x, z in ((11, 0), (11, 1), (11, 2)) for y in (64, 65)},
        player=farmhand(("harvest the wheat", 1))), ["settled", "farming", "mended", "farmed", "returned"], None),
    "picks up what lies far across the field": (dict(orders=2, seconds=110, containers={"-3,64,-3": {}}, blocks=plot(lambda x, z: "wheat:7" if x < 6 else "wheat:3"),
        items=[["wheat", [24.5, 64, z+.5]] for z in (-9, 0, 9)] + [["wheat_seeds", [-12.5, 64, 12.5]]], clean=True, player=farmhand(("harvest the wheat", 1))),
        ["settled", "farming", "farmed", "returned"], None),
    "keeps steps back to pick things up": (dict(orders=2, seconds=110, policy=dict(expedition=dict(actions=75)), containers={"-3,64,-3": {}}, blocks=plot(lambda x, z: "wheat:7"),
        clean=True, player=farmhand(("harvest the wheat", 1))), ["settled", "farming", "farmed", "returned"], None),
    "Caesar knows that the owner has sent him to the farm": (dict(orders=3, seconds=60, policy=ALERT, containers={"-3,64,-3": dict(oak_log=16, coal=8)}, stock=dict(stone_pickaxe=1, iron_sword=1),
        blocks=plot(lambda x, z: "wheat:7" if x == 4 else "wheat:3"), unsaid="looked at the farm", player=farmhand(("work on the farm", 1))), None, None),
    "Caesar knows that the other one is at the farm": (dict(orders=2, seconds=60, policy=ALERT, theirs=["crop-wheat"], containers={"-3,64,-3": dict(oak_log=16, coal=8, wheat=6)}, stock=dict(stone_pickaxe=1, iron_sword=1),
        blocks=plot(lambda x, z: "wheat:7"), unsaid="looked at the farm", player=farmhand()), None, None),
    "seeds for a bare field": (dict(orders=2, seconds=80, grass=3, containers={"-3,64,-3": {}}, blocks={f"{x},63,{z}": "farmland" for x in (6, 7) for z in (0, 1)} | {f"{x},64,{z}": "air" for x in (6, 7) for z in (0, 1)},
        player=farmhand(("plant the wheat", 1)), planted="wheat:0"), ["settled", "farming", "getting", "learned_plant", "farmed"], None),
    "comes back from far away with seeds": (dict(orders=2, seconds=100, containers={"-3,64,-3": {}}, blocks={f"{x},63,{z}": "farmland" for x in (-20, -19) for z in (0, 1)}
        | {f"{x},64,{z}": "short_grass" for x, z in [(24, 0), (24, 1), (25, 0), (25, 1), *((x, z) for x in range(44, 52) for z in range(-4, 5))]},
        player=farmhand(("plant the wheat", 1)), planted="wheat:0"), ["settled", "farming", "getting", "learned_plant", "farmed"], None),
    "a recipe of the server's own": (dict(orders=2, recipes=[OWN], stock=dict(cobblestone=3, stick=2, crafting_table=1), player=dict(at=[2.5, 64, 2.5], script=[
        dict(say="Hermione, how do you make a bell?", replies=1), dict(say="Agent, make a bell", replies=2)]), holds="bell"), ["Hermione recipes", "Hermione recipe_table", "Caesar supplied", "made"], None),
    "a small recipe of the server's own": (dict(recipes=[dict(cells=[["cobblestone"], ["dirt", "sand"]], makes="clay_ball", made=2)], stock=dict(cobblestone=1, sand=1),
        player=dict(at=[2.5, 64, 2.5], script=[dict(say="Agent, make two clay balls", replies=1)]), holds="clay_ball"), ["Hermione recipes", "Caesar supplied", "made"], None),
    "recipes with unknown things": (dict(recipes=[OWN, dict(cells=[["mod_ore"]], makes="bell")], player=dict(at=[2.5, 64, 2.5], script=[
        dict(say="Agent, look up the recipes", replies=2)])), ["Hermione recipes", "Hermione strange", "Hermione recipes", "Hermione strange"], None),
    "asks for recipes": (dict(orders=3, player=dict(at=[2.5, 64, 2.5], script=[dict(say="Agent, how do I make bread"), dict(say="Agent, look up a castle", replies=1), dict(say="Agent, look up recipes", replies=2)])),
        ["Hermione recipe_table", "Hermione cannot", "Hermione bookless"], None),
    "asks what there is": (dict(orders=5, containers={"-3,64,-3": dict(raw_iron=3)}, player=farmhand(("take stock", 1), ("is there raw iron in the chest?", 3), ("do we have any bread?", 4), ("have you seen a fox?", 5))),
        ["settled", "Hermione counting", "Hermione owned", "Hermione owned", "Hermione unheld", "Hermione untracked"], None),
    "harvests pumpkins": (dict(orders=2, seconds=60, containers={"-3,64,-3": {}}, chest={"-3,64,-3": dict(pumpkin=5)}, blocks=PATCH | {"14,64,4": "pumpkin"},
        player=farmhand(("harvest the pumpkins", 1))), ["settled", "farming", "farmed", "returned"], None),
    "mends a trampled pumpkin patch": (dict(orders=3, seconds=110, containers={"-3,64,-3": dict(pumpkin_seeds=12, wooden_hoe=1)}, holds="wooden_hoe", there=["pumpkin_stem:0", 12, 0, 3],
        blocks={f"{x},63,{z}": "farmland" for x in range(6, 10) for z in range(-3, 4) if (x+z) % 2 == 0} | {f"{x},64,{z}": "pumpkin_stem:3" for x in range(6, 10) for z in range(-3, 4) if (x+z) % 2 == 0}
        | {"9,63,0": "water", "11,64,0": "pumpkin", "12,64,1": "pumpkin"}, player=farmhand(("take stock", 1), ("harvest the pumpkins", 3)), sprouted=10), None, None),
    "plants melons from a slice": (dict(orders=3, seconds=60, containers={"-3,64,-3": dict(melon_slice=1)}, chest={"-3,64,-3": {}},
        blocks={f"{x},63,{z}": "farmland" for x in (6, 7) for z in range(0, 4)}, player=farmhand(("take stock", 1), ("plant melons", 3)), planted="melon_stem:0"),
        None, None),
    "plants at the tree farm he is told about": (dict(orders=4, seconds=110, containers={"-3,64,-3": dict(oak_sapling=3)}, there=["oak_sapling", 44, 0, 20],
        player=farmhand(("take stock", 1), ("plant some trees", 4)) | dict(script=[dict(say="Agent, this is home"), dict(say="Agent, take stock", replies=1), dict(say="Hermione, this is the tree farm at 44 64 0", replies=3), dict(say="Agent, plant some trees", replies=4)])),
        None, None),
    "reads the name of a farm from its sign": (dict(orders=3, seconds=80, containers={"-3,64,-3": {}}, stock=dict(wheat_seeds=4, beetroot_seeds=2), planted="beetroots:0", wheat=0,
        signs={"9,64,0": dict(facing="south", text="Beet\nfarm")}, blocks={f"{x},63,{z}": "farmland" for x in (6, 7) for z in (0, 1)},
        player=farmhand(("plant the wheat", 2), ("plant beets", 5))), None, None),
    "one farm for wheat and beets": (dict(orders=3, seconds=110, containers={"-3,64,-3": dict(bucket=1, wooden_hoe=1)}, stock=dict(wheat_seeds=2, beetroot_seeds=2), there=["beetroots:0", 9, 0, 32], wheat=2,
        signs={"9,64,0": dict(facing="south", text="Wheat and\nbeet farm")}, blocks=POND | {f"{x},63,{z}": "farmland" for x in (6, 7) for z in (0, 1)},
        player=farmhand(("plant the wheat", 2), ("plant beets", 5))), None, None),
    "lays out beets at the beet farm": (dict(orders=4, seconds=110, containers={"-3,64,-3": dict(beetroot_seeds=3, bucket=1, wooden_hoe=1)}, there=["beetroots:0", 44, 0, 12],
        blocks=POND | plot(lambda x, z: "wheat:3"), player=dict(FARMER, script=[dict(say="Agent, this is home"), dict(say="Agent, take stock", replies=1), dict(say="Hermione, this is the beet farm at 44 64 0", replies=3),
        dict(say="Agent, make a beet farm", replies=4)])), None, None),
    "clears the wild trees at the tree farm and plants": (dict(orders=2, seconds=110, containers={"-3,64,-3": {}}, stock=dict(oak_sapling=2), trees=[[17, 3], [22, -3]], there=["oak_sapling", 17, 3, 1],
        chest={"-3,64,-3": dict(oak_log=10)}, signs={"12,64,0": dict(facing="south", text="Tree farm")}, player=farmhand(("take stock", 1), ("plant some trees", 2))), None, None),
    "takes an axe to the trees": (dict(orders=3, seconds=110, containers={"-3,64,-3": dict(cobblestone=5, stick=4, crafting_table=1)}, trees=[[8, 4], [8, 8]], stock=dict(oak_sapling=2), holds="stone_axe",
        player=farmhand(("take stock", 1), ("harvest the tree farm", 3))), None, None),
    "Caesar thinks of the tree farm": (dict(orders=2, seconds=110, policy=ALERT, containers={"-3,64,-3": dict(oak_log=20, coal=8, bread=9)}, stock=dict(stone_pickaxe=1, iron_sword=1), trees=[[16, 4], [21, -3]],
        signs={"12,64,0": dict(facing="south", text="Tree farm")}, chest={"-3,64,-3": dict(oak_log=30, coal=8, bread=9)}, player=farmhand()),
        ["Hermione noted", "settled", "Hermione counting", "Caesar idea_grove", "farming", "felled", "returned"], None),
    "plants a tree farm": (dict(orders=2, seconds=80, containers={"-3,64,-3": {}}, stock=dict(spruce_sapling=3), planted="spruce_sapling",
        player=farmhand(("plant some trees", 1))), ["settled", "farming", "planted"], None),
    "plants a sapling from the chest": (dict(orders=3, seconds=80, containers={"-3,64,-3": dict(oak_sapling=1)}, chest={"-3,64,-3": {}}, planted="oak_sapling",
        player=farmhand(("take stock", 1), ("work on the tree farm", 3))), ["settled", "Hermione counting", "Hermione owned", "farming", "withdrew", "planted_one"], None),
    "harvests the tree farm": (dict(orders=2, seconds=110, containers={"-3,64,-3": {}}, stock=dict(oak_sapling=2), trees=[[8, 4], [8, 8]], planted="oak_sapling", chest={"-3,64,-3": dict(oak_log=10)},
        player=farmhand(("can you harvest the tree farm?", 1))), ["settled", "farming", "felled", "returned"], None),
    "one tree when asked for one": (dict(orders=2, seconds=110, containers={"-3,64,-3": {}}, stock=dict(oak_sapling=2), trees=[[8, 4], [8, 8]], planted="oak_sapling", chest={"-3,64,-3": dict(oak_log=5)},
        player=farmhand(("harvest a tree for me", 1))), ["settled", "getting", "delivered"], None),
    "wood from the tree farm by himself": (dict(orders=2, seconds=110, policy=ALERT, containers={"-3,64,-3": dict(oak_log=11, coal=8)}, stock=dict(stone_pickaxe=1, iron_sword=1),
        trees=[[8, 4], [8, 8]], chest={"-3,64,-3": dict(oak_log=21, coal=8)}, player=farmhand()), ["settled", "Hermione counting", "Caesar idea_stock", "getting", "delivered"], None),
    "ten bread": (dict(orders=2, seconds=80, containers={"-3,64,-3": dict(wheat=30, oak_log=4)}, stock=dict(crafting_table=1), holds="bread",
        player=farmhand(("make ten bread", 1))), None, None),
    "gets sand for glass": (dict(orders=2, seconds=110, blocks=pool(range(14, 20), range(-3, 4), "sand"), containers={"-3,64,-3": dict(oak_log=6, cobblestone=8)}, stock=dict(crafting_table=1), holds="glass",
        player=farmhand(("make two glass", 1))), None, None),
    "another chest when home is full": (dict(orders=2, seconds=80, full=True, blocks=pool(range(5, 9), range(-3, 4), "sand"), containers={"-3,64,-3": dict(oak_log=6)}, stock=dict(crafting_table=1),
        player=farmhand(("get two sand", 1))), ["settled", "getting", "withdrew", "chested", "delivered"], None),
    "another chest from the edge of a field": (dict(orders=2, seconds=100, full=True, blocks=pool(range(5, 9), range(-3, 4), "sand") | {f"{x},63,{z}": "farmland:7" for x in range(-9, 3) for z in range(-12, -4)},
        containers={"-3,64,-6": dict(oak_log=6)}, stock=dict(crafting_table=1), player=farmhand(("get two sand", 1))), ["settled", "getting", "withdrew", "chested", "delivered"], None),
    "a third chest beside two full double ones": (dict(orders=2, seconds=80, full=True, blocks=pool(range(5, 9), range(-3, 4), "sand"),
        containers={"-3,64,-3": dict(oak_log=6), "-3,64,-2": {}, "-3,64,2": dict(dirt=64), "-3,64,3": {}}, halves={"-3,64,-2": "-3,64,-3", "-3,64,3": "-3,64,2"}, doubles=2, stock=dict(crafting_table=1),
        player=farmhand(("get two sand", 1))), ["settled", "getting", "withdrew", "chested", "delivered"], None),
    "makes a double chest": (dict(orders=2, seconds=80, full=True, doubles=1, blocks=pool(range(5, 9), range(-3, 4), "sand"), containers={"-3,64,-3": dict(oak_log=6)}, stock=dict(crafting_table=1),
        player=farmhand(("get two sand", 1))), ["settled", "getting", "withdrew", "chested", "delivered"], None),
    "pigs in the way of the table": (dict(orders=2, seconds=60, nosy="crafting_table", holds="wooden_pickaxe", containers={"-3,64,-3": dict(oak_log=9)},
        player=farmhand(("make a wooden pickaxe", 1))), None, None),
    "pigs in the way of the chest": (dict(orders=2, seconds=80, full=True, doubles=1, nosy="chest", blocks=pool(range(5, 9), range(-3, 4), "sand"), containers={"-3,64,-3": dict(oak_log=6)}, stock=dict(crafting_table=1),
        player=farmhand(("get two sand", 1))), ["settled", "getting", "withdrew", "chested", "delivered"], None),
    "a table when the chest stands in a narrow lane": (dict(orders=2, seconds=80, holds="wooden_pickaxe", containers={"0,64,-11": dict(oak_log=9)},
        blocks={f"{x},{y},{z}": "stone" for x in (-1, 1) for z in range(-12, -2) for y in (64, 65)} | {f"0,{y},-12": "stone" for y in (64, 65)},
        player=farmhand(("make a wooden pickaxe", 1))), None, None),
    "two trips in a row": (dict(MINER, orders=4, seconds=110, policy=dict(SHORT, expedition=dict(actions=30)), containers={"-3,64,-3": dict(cobblestone=8, torch=48, stone_pickaxe=3, bread=9)}, player=miner(dict(told=["down the mine", 1], say="Agent, go mining"))),
        [*OUTSET, "queued", "Magellan tunnel", "ascending", "mined", "returned", "Caesar idea_mine", "withdrew", "Caesar room_short", "descending", "Cortes tunnel", "ascending", "unmined", "returned"], None),
    "digs although getting ready took long": (dict(MINER, orders=3, policy=dict(SHORT, expedition=dict(actions=24), mine=dict(trip=8, fresh=6)), items=[["wheat_seeds", [9.5, 62, .5]]],
        player=miner(), says="Back from the mine with", treasure=dict(cobblestone=12), shuns=["iron, 1 wheat seeds"]), None, None),
    "a trip to the mine": (dict(MINER, orders=3, policy=SHORT, player=miner()), [*OUTSET, "Magellan tunnel", "ascending", "mined", "returned"], None),
    "asked for a comparator without quartz": (dict(orders=2, seconds=60, policy=PATIENT, blocks={"-3,64,3": "crafting_table"}, containers={"-3,64,-3": WORKSHOP}, stock=dict(stone_pickaxe=1, iron_sword=1),
        says="We can get quartz from the Nether", unsaid="I couldn't finish", player=farmhand(("make a comparator", 1))), ["settled", "Hermione counting", "Caesar needs", "Hermione origin", "Caesar wish_way", "wish_kept"], None),
    "opens a portal for a comparator": (dict(QUEST, opened=True, says="That made obsidian of 40 blocks", blocks=QUEST["blocks"] | lake(26, -4)), None, None),
    "first lava is only a fall": (dict(QUEST, opened=True, says="I'll look for another way", blocks=QUEST["blocks"] | lake(36, -4) | {f"{x},64,{z}": "lava:3" for x in range(-16, -12) for z in range(0, 4)}), None, None),
    "takes the obsidian that is there": (dict(QUEST, opened=True, unsaid="water on the lava", blocks=QUEST["blocks"] | lake(26, -4) | {f"{x},{y},-14": "obsidian" for x in range(-14, -2) for y in (64, 65)}), None, None),
    "has the obsidian in the chest": (dict(QUEST, opened=True, unsaid="water on the lava", blocks=QUEST["blocks"] | lake(26, -4), containers={"-3,64,-3": QUEST["containers"]["-3,64,-3"] | dict(obsidian=12)}), None, None),
    "makes the pickaxe for it first": (dict(QUEST, opened=True, says="Done. I have the diamond pickaxe", blocks=QUEST["blocks"] | lake(26, -4), containers={"-3,64,-3": QUEST["containers"]["-3,64,-3"] | dict(diamond_pickaxe=0, diamond=5)}), None, None),
    "goes the same way for something else": (dict(QUEST, opened=True, says="I see a way to the daylight detector", blocks=QUEST["blocks"] | lake(26, -4), containers={"-3,64,-3": QUEST["containers"]["-3,64,-3"] | dict(glass=6, oak_slab=6)}, player=farmhand(("make a daylight detector", 1))), None, None),
    "fetches quartz from the Nether": (dict(QUEST, nether=NETHER, visits=1, seconds=80, says="Here is the comparator you asked for", blocks=QUEST["blocks"] | lake(26, -4)), None, None),
    "quartz deep in the rock": (dict(TRIP, says="Here is the comparator you asked for", nether=dict(gate=[0, 70, 0], blocks={f"{x},{y},14": "nether_quartz_ore" for x in range(0, 3) for y in (70, 71)}, rooms=[[-3, 70, 1, 3, 73, 3], [0, 71, 4, 0, 71, 13]])), None, None),
    "lava beside the quartz": (dict(TRIP, says="Here is the comparator you asked for", nether=dict(NETHER, blocks=VEIN | {f"{x},{y},{z}": "lava" for x in range(5, 9) for y in (69, 72) for z in (14, 15)} | {f"{x},69,{z}": "lava" for x in range(-2, 9) for z in (6, 7, 8)})), None, None),
    "no quartz in the Nether": (dict(TRIP, policy=dict(QUEST["policy"], means=dict(beyond=dict(turns=5))), says="without any quartz", unsaid="Here is the comparator", nether=dict(NETHER, blocks={})), None, None),
    "zombies in the Nether": (dict(TRIP, heals=True, says="Here is the comparator you asked for", nether=dict(NETHER, mobs=[dict(name="wither_skeleton", at=[9.5, 70, 9.5]), dict(name="zombified_piglin", at=[-4.5, 70, 9.5], speed=0)])), None, None),
    "a hoglin in the Nether": (dict(TRIP, heals=True, says="Here is the comparator you asked for", nether=dict(NETHER, mobs=[dict(name="hoglin", at=[9.5, 70, 9.5], health=40, hurts=5)])), None, None),
    "piglins in the Nether": (dict(TRIP, says="Here is the comparator you asked for", unsaid="There's a piglin", nether=dict(NETHER, mobs=[dict(name="piglin", at=[x + .5, 70, 9.5], hurts=6) for x in (-3, 9)])), None, None),
    "a ghast in the Nether": (dict(TRIP, heals=True, orders=4, says="I'll try again later", unsaid="signing out", nether=dict(NETHER, mobs=[dict(name="ghast", at=[6.5, 73, 5.5], hurts=4)])), None, None),
    "called back from the Nether": (dict(TRIP, orders=5, says="you called me", player=dict(FARMER, script=[dict(say="Agent, this is home"), dict(say="Agent, make a comparator", replies=1), dict(say="Agent, come here", told=["I see quartz here", 1], wait=20)])), None, None),
    "cut off in the Nether": (dict(TRIP, orders=6, fault="nether_quartz_ore", says="I have the comparator"), None, None),
    "signs in again in the Nether": (dict(start=[5.5, 70, 8.5], away=True, left=[30.5, 64, .5], nether=NETHER, visits=0, heals=True, blocks=pool((), ()), stock=dict(diamond_pickaxe=1, cobblestone=20), says="I'm still in the Nether",
                                     player=dict(at=[20.5, 64, .5], script=[dict(COME, replies=1)])), None, True),
    "too late in the day for the lava": (dict(QUEST, time=10800, opened=False, seconds=40, says="too late in the day to go that far", unsaid="pouring water", blocks=QUEST["blocks"] | lake(40, -4)), None, None),
    "a zombie at the lava": (dict(QUEST, orders=6, opened=True, blocks=QUEST["blocks"] | lake(26, -4), mobs=[dict(name="zombie", at=[22.5, 64, 8.5], sighted=True)], stock=dict(stone_pickaxe=1, iron_sword=1, bread=5), heals=True, seconds=80), None, None),
    "a zombie on the way to the lava": (dict(QUEST, orders=4, opened=True, unsaid="You carry more than you need", policy=dict(ALERT, goals=dict(chores=0), home=dict(range=14)), blocks=QUEST["blocks"] | lake(36, -4), mobs=[dict(name="zombie", at=[30.5, 64, 9.5], sighted=True)], stock=dict(stone_pickaxe=1, iron_sword=1, bread=5), heals=True, seconds=80), None, None),
    "called away while he digs obsidian": (dict(QUEST, orders=6, opened=True, blocks=QUEST["blocks"] | lake(26, -4), player=dict(FARMER, script=[dict(say="Agent, this is home"), dict(say="Agent, make a comparator", replies=1), dict(say="Agent, come here", told=["digging obsidian", 1], wait=60)])), None, None),
    "makes the comparator when quartz turns up": (dict(orders=3, seconds=80, holds="comparator", policy=PATIENT, blocks={"-3,64,3": "crafting_table"}, containers={"-3,64,-3": WORKSHOP}, stock=dict(stone_pickaxe=1, iron_sword=1),
        player=dict(FARMER, script=[dict(say="Agent, this is home"), dict(say="Agent, make a comparator", replies=1), dict(say="Agent, there is quartz in the chest", told=["in mind", 1], wait=20, put=dict(quartz=1))])), None, None),
    "gets ready for the Nether by himself": (dict(orders=4, seconds=80, holds="flint_and_steel", policy=dict(ALERT, initiative=dict(idle_seconds=3)), blocks={"-3,64,3": "crafting_table"}, containers={"-3,64,-3": dict(WORKSHOP, flint=2, iron_ingot=3)},
        stock=dict(stone_pickaxe=1, iron_sword=1), says="As far as I can, I've done it for: comparator", player=farmhand(("make a comparator", 1))), None, None),
    "asked where things come from": (dict(orders=4, seconds=30, policy=PATIENT, player=farmhand(("where do we get quartz", 1), ("where does wheat come from", 2), ("how do we get foo", 3))),
        ["settled", "Hermione origin", "Hermione origin", "Hermione origin_unknown"], None),
    "a smoker takes any logs": (dict(orders=2, seconds=60, holds="smoker", policy=PATIENT, blocks={"-3,64,3": "crafting_table"}, containers={"-3,64,-3": dict(WORKSHOP, furnace=1)}, stock=dict(stone_pickaxe=1, iron_sword=1),
        player=farmhand(("make a smoker", 1))), ["settled", "Hermione counting", "Caesar supplied", "withdrew", "made"], None),
    "goes back to the mine by himself": (dict(MINER, advised=True, orders=4, policy=dict(ALERT, mine=dict(trip=8), initiative=dict(idle_seconds=5, priority=["tidy", "press", "sort", "farm", "make", "tool", "mine"])), containers={"-3,64,-3": dict(cobblestone=70, torch=40, stone_pickaxe=3, bread=9, coal=10, wheat_seeds=9, iron_sword=1, crafting_table=1)},
        player=miner(dict(replies=15, say="Agent, stop"))),
        [*OUTSET, "Magellan tunnel", "ascending", "mined", "returned", "Caesar idea_mine", "withdrew", "Caesar room_short", "descending", "Cortes tunnel", "stopped"], None),
    "puts back a step that is gone": (dict(MINER, orders=3, policy=SHORT, player=miner(dict(told=["Dig north", 1], lay={"21,48,0": "air"})), says="A step of the stairs was gone at 21 48 0"),
        [*OUTSET, "Magellan tunnel", "ascending", "step_mended", "mined", "returned"], None),
    "puts back a step beside an opening": (dict(MINER, orders=3, policy=SHORT, player=miner(dict(told=["Dig north", 1], lay={f"21,{y},{z}": "air" for y, z in ((48, 0), (49, 1), (50, 1), (51, 1))})), says="A step of the stairs was gone at 21 48 0"),
        [*OUTSET, "Magellan tunnel", "ascending", "step_mended", "mined", "returned"], None),
    "has had enough of mining": (dict(MINER, orders=4, seconds=150, policy=dict(ALERT, mine=dict(trip=60), timing=dict(least=.01, work=dict(mine=dict(minutes=.02))), interests=dict(mining=.2), initiative=dict(idle_seconds=5, priority=["tidy", "mine"])),
        containers={"-3,64,-3": dict(cobblestone=70, torch=40, stone_pickaxe=3, bread=9, coal=10, iron_sword=1, crafting_table=1)},
        player=miner(dict(told=["Back from the mine", 2], say="Agent, stop")), says="I'm coming up: that's enough digging for me."), None, None),
    "stays in the mine for as long as he likes": (dict(MINER, orders=4, seconds=150, policy=dict(ALERT, mine=dict(trip=4, actions=12), timing=dict(least=.01, work=dict(mine=dict(minutes=.06))), interests=dict(mining=.2), initiative=dict(idle_seconds=5, priority=["tidy", "mine"])),
        containers={"-3,64,-3": dict(cobblestone=70, torch=40, stone_pickaxe=3, bread=9, coal=10, iron_sword=1, crafting_table=1)},
        player=miner(dict(told=["Back from the mine", 2], say="Agent, stop")), says="I'm coming up: that's enough digging for me."), None, None),
    "wins a fight in the mine and goes on": (dict(MINER, orders=3, policy=SHORT, mobs=[dict(name="zombie", at=[24.5, 47, .5])], player=miner()),
        [*OUTSET, "fighting*", "safe", "Magellan tunnel", "ascending", "mined", "returned"], None),
    "leaves the mine for a creeper": (dict(MINER, orders=3, policy=SHORT, mobs=[dict(name="creeper", at=[25.5, 46, .5])], player=miner()), None, None),
    "home from the mine": (dict(MINER, orders=4, policy=SHORT, player=miner(dict(replies=6, wait=200, say="Agent, stop"), dict(replies=7, say="Agent, go home"))),
        [*OUTSET, "stopped", "homeward", "homecoming"], None),
    "comes down to the owner": (dict(MINER, orders=3, policy=SHORT, player=miner(dict(replies=6, wait=40, to=[20.5, 51, .5], say="Agent, come here"))), None, None),
    "night over the mine": (dict(MINER, orders=3, policy=SHORT, player=miner(dict(replies=6, wait=200, time=14000), dict(replies=9, wait=300, time=100))),
        [*OUTSET, "Magellan tunnel", "ascending", "underground", "mined", "returned"], None),
    "home from a mine named on its stairs": (dict(MINER, blocks=STAIRS | {f"{x},{y},{z}": "stone" for x in range(5, 12) for y in (65, 66, 67) for z in (-1, 1)} | {f"{x},67,0": "stone" for x in range(5, 12)},
        orders=3, policy=SHORT, player=dict(FARMER, script=[dict(say="Agent, this is home"), dict(replies=1, to=[9.5, 61, .5], say="Agent, this is the mine"),
            dict(replies=2, say="Agent, go mining")])), [*OUTSET, "Magellan tunnel", "ascending", "mined", "returned"], None),
    "makes a room in the mine": (dict(MINER, orders=4, seconds=150, policy=dict(SHORT, mine=dict(trip=8, room=dict(trip=24))),
        containers={"-3,64,-3": dict(cobblestone=60, torch=40, stone_pickaxe=3, bread=9, oak_log=80, coal=60, charcoal=12)},
        player=miner(dict(told=["Back from the mine", 1], wait=300, say="Agent, go mining"))),
        [*OUTSET[:5], "Caesar supplied", "withdrew", "made", "descending", "Magellan tunnel", "ascending", "mined", "returned", "Caesar idea_mine", "withdrew",
         "Caesar supplied", "withdrew", "made", "Caesar supplied", "made", "Caesar supplied", "withdrew", "made", *["withdrew"]*3, "descending", "room_begin", "Hermione room_ready", "Cortes tunnel", "ascending", "unmined", "returned"], None),
    "digs through gravel": (dict(MINER, orders=3, policy=SHORT, blocks=STAIRS | {f"26,{y},-2": "gravel" for y in range(45, 51)}
        | {"26,44,-3": "gravel", "26,45,-3": "gravel", "26,43,-4": "gravel"}, player=miner()),
        [*OUTSET, "Magellan tunnel", "ascending", "mined", "returned"], None),
    "digs for the redstone an order needs": (dict(MINER, orders=3, seconds=150, holds="redstone_torch", policy=dict(SHORT, mine=dict(trip=24, depths=dict(diamond=52, redstone=52)), initiative=dict(idle_seconds=9999)), says="Done. I have the redstone torch",
        blocks={k: v for k, v in STAIRS.items() if not v.endswith("ore")} | {"20,52,1": "redstone_ore", "-3,64,3": "crafting_table"},
        containers={"-3,64,-3": dict(cobblestone=70, torch=40, stone_pickaxe=3, iron_pickaxe=1, bread=9, coal=10, stick=10, oak_planks=10)},
        player=dict(FARMER, script=[dict(say="Agent, this is home"), dict(replies=1, to=[6.5, 64, .5], say="Agent, this is the mine"), dict(replies=2, say="Agent, make a redstone torch")])), None, None),
    "takes the iron pickaxe for ore that was too hard": (dict(MINER, orders=5, seconds=150, policy=SHORT, brews="redstone",
        blocks={k: v for k, v in STAIRS.items() if not v.endswith("ore")} | {"20,52,1": "redstone_ore"},
        containers={"-3,64,-3": dict(cobblestone=8, torch=40, stone_pickaxe=3, bread=9, stick=4)}, stock=dict(iron_sword=1, crafting_table=1),
        player=miner(dict(told=["Back from the mine", 1], wait=100, put=dict(iron_ingot=9, stick=8)), dict(told=["Back from the mine", 1], wait=200, say="Agent, take stock"),
                     dict(told=["Back from the mine", 1], wait=300, say="Agent, go mining"))), None, None),
    "fetches the iron pickaxe from the chest for a diamond": (dict(MINER, orders=5, seconds=150, policy=SHORT, brews="diamond",
        blocks={k: v for k, v in STAIRS.items() if not v.endswith("ore")} | {"20,52,1": "diamond_ore"},
        containers={"-3,64,-3": dict(cobblestone=8, torch=40, stone_pickaxe=3, bread=9)},
        player=miner(dict(told=["Back from the mine", 1], wait=100, put=dict(iron_pickaxe=1)), dict(told=["Back from the mine", 1], wait=200, say="Agent, take stock"),
                     dict(told=["Back from the mine", 1], wait=300, say="Agent, go mining"))), None, None),
    "mines with the diamond pickaxe": (dict(MINER, orders=3, seconds=150, policy=SHORT, brews="diamond",
        blocks={k: v for k, v in STAIRS.items() if not v.endswith("ore")} | {"20,52,1": "diamond_ore"},
        containers={"-3,64,-3": dict(torch=40, diamond_pickaxe=1, bread=9)}, player=miner()), None, None),
    # Somebody else digs for iron at the height he would choose himself.
    "mines beside another agent": (dict(MINER, orders=3, policy=SHORT, player=miner(), theirs=["mine-1", "mine-room", "mine-goal-raw_iron", "mine-height-45"], shuns=["for iron", *(f"height {y}." for y in range(42, 49))]),
        [*OUTSET, "Magellan tunnel", "ascending", "mined", "returned"], None),
    "no place left in the mine": (dict(MINER, orders=3, policy=SHORT, player=miner(), theirs=["mine-1", "mine-2"]), ["settled", "Hermione noted", "claimed"], None),
    "waits for another agent in the mining room": (dict(MINER, orders=4, seconds=190, policy=dict(SHORT, mine=dict(trip=8, room=dict(trip=24))), brews="coal", hoard=20, occupied=20,
        containers={"-3,64,-3": dict(cobblestone=60, torch=40, stone_pickaxe=3, bread=9, oak_log=80, coal=24)},
        blocks={k: v for k, v in STAIRS.items() if not v.endswith("ore")} | {f"{x},{y},1": "coal_ore" for x in (15, 16, 17) for y in (70-x, 71-x)},
        player=miner(dict(told=["Back from the mine", 1], wait=300, say="Agent, go mining"))), None, None),
    "goes home first when he is sent to the mine from far away": (dict(MINER, orders=4, seconds=150, policy=SHORT, player=dict(FARMER, script=[*miner()["script"][:2],
        dict(replies=2, to=[38.5, 64, .5], say="Agent, come here"), dict(told=["I'm here", 1], wait=40, say="Agent, go mining")])),
        ["settled", "Hermione noted", "coming", "arrived", *OUTSET[2:], "Magellan tunnel", "ascending", "mined", "returned"], None),
    "says that there is enough": (dict(MINER, orders=3, policy=SHORT, player=miner(), shuns=["low on"], containers={"-3,64,-3": dict(cobblestone=8, torch=20, stone_pickaxe=1, bread=5, coal=90, iron_ingot=70, copper_ingot=70)}),
        [*OUTSET[:3], "Caesar idea_mine_more", *OUTSET[4:], "Magellan tunnel", "ascending", "mined", "returned"], None),
    "asks for the iron pickaxe before a trip": (dict(MINER, orders=7, seconds=170, policy=SHORT, brews="redstone",
        blocks={k: v for k, v in STAIRS.items() if not v.endswith("ore")} | {"20,52,1": "redstone_ore"},
        containers={"-3,64,-3": dict(cobblestone=8, torch=40, stone_pickaxe=3, bread=9, stick=4)}, stock=dict(iron_sword=1, crafting_table=1),
        player=miner(dict(told=["Back from the mine", 1], wait=100, put=dict(iron_ingot=3)), dict(told=["Back from the mine", 1], wait=200, say="Agent, take stock"),
                     dict(told=["Back from the mine", 1], wait=300, say="Agent, go mining"),
                     dict(told=["We have little to make the iron pickaxe", 1], wait=20, say="Agent, make 1 iron pickaxe"), dict(told=["I have the iron pickaxe", 1], wait=40, say="Agent, go mining"))), None, None),
    "ore behind the hole that ore left": (dict(MINER, orders=3, policy=SHORT, brews="raw_iron", blocks={k: v for k, v in STAIRS.items() if not v.endswith("ore")}
        | {f"26,{y},{z}": "iron_ore" for y in (46, 47) for z in (-4, -5, -6)}, player=miner()), None, None),
    "takes the coal in the floor and closes the hole": (dict(MINER, orders=3, seconds=150, policy=dict(ALERT, mine=dict(trip=12), initiative=dict(idle_seconds=9999)), brews="coal",
        blocks={k: v for k, v in STAIRS.items() if not v.endswith("ore")} | {"25,44,-4": "coal_ore", "25,44,-5": "coal_ore"}, whole=["25,44,-4", "25,44,-5"], player=miner()), None, None),
    "takes ore out of a step of the stairs": (dict(MINER, orders=3, seconds=150, policy=SHORT, brews="raw_copper", stock=dict(iron_sword=1, cobblestone=6),
        blocks={k: v for k, v in STAIRS.items() if not v.endswith("ore")} | {"15,54,0": "copper_ore"}, whole=["15,54,0"], player=miner()), None, None),
    "uses worn pickaxes up": (dict(MINER, orders=3, seconds=150, policy=dict(ALERT, mine=dict(trip=40), initiative=dict(idle_seconds=9999)), wears=6,
        containers={"-3,64,-3": dict(cobblestone=60, torch=40, stone_pickaxe=8, bread=9, oak_log=9)}, worn={"-3,64,-3": dict(stone_pickaxe=[130, 129, 130, 130, 129, 130])},
        blocks={k: v for k, v in STAIRS.items() if not v.endswith("ore")}, player=miner()), None, None),
    "goes coal mining when asked": (dict(MINER, orders=3, seconds=150, policy=dict(ALERT, mine=dict(trip=12), initiative=dict(idle_seconds=9999)), brews="coal", stock=dict(iron_sword=1, cobblestone=9),
        blocks={k: v for k, v in STAIRS.items() if not v.endswith("ore")} | {"15,54,0": "coal_ore"}, whole=["15,54,0"],
        player=dict(FARMER, script=[*miner()["script"][:2], dict(replies=2, say="Agent, go coal mining")])), None, None),
    "coal from the mining room goes home": (dict(MINER, orders=4, seconds=170, policy=dict(SHORT, mine=dict(trip=8, room=dict(trip=24))), brews="coal", hoard=20,
        containers={"-3,64,-3": dict(cobblestone=60, torch=40, stone_pickaxe=3, bread=9, oak_log=80, coal=24)},
        blocks={k: v for k, v in STAIRS.items() if not v.endswith("ore")} | {f"{x},{y},1": "coal_ore" for x in (15, 16, 17) for y in (70-x, 71-x)},
        player=miner(dict(told=["Back from the mine", 1], wait=300, say="Agent, go mining"))), None, None),
    "empties the chest in the mining room": (dict(MINER, orders=5, seconds=200, policy=dict(ALERT, mine=dict(trip=8, room=dict(trip=24)), initiative=dict(idle_seconds=9999)), brews="coal", hoard=40,
        containers={"-3,64,-3": dict(cobblestone=60, torch=64, stone_pickaxe=5, bread=9, oak_log=80)}, blocks={k: v for k, v in STAIRS.items() if not v.endswith("ore")},
        player=miner(dict(told=["Back from the mine", 1], wait=300, say="Agent, go mining"), dict(told=["Back from the mine", 2], wait=300, deep=dict(coal=60, diamond=3), say="Agent, go mining")), treasure=dict(diamond=3)), None, None),
    "brings home what lies in the mining room": (dict(MINER, orders=5, seconds=200, policy=dict(ALERT, mine=dict(trip=8, room=dict(trip=24)), initiative=dict(idle_seconds=9999)), brews="coal", hoard=60, deeper=["oak_log"],
        containers={"-3,64,-3": dict(cobblestone=60, torch=64, stone_pickaxe=5, bread=9, oak_log=80)}, blocks={k: v for k, v in STAIRS.items() if not v.endswith("ore")},
        player=miner(dict(told=["Back from the mine", 1], wait=300, say="Agent, go mining"), dict(told=["Back from the mine", 2], wait=300, deep=dict(coal=90, diamond=3, raw_iron=100, iron_ingot=70), say="Agent, get mined items from the mineroom")),
        treasure=dict(diamond=3, raw_iron=100, iron_ingot=70)), None, None),
    "there is no mining room yet": (dict(MINER, orders=3, seconds=60, player=dict(FARMER, script=[*miner()["script"][:2], dict(replies=2, say="Agent, empty the mining room")])), None, None),
    "keeps actions back for the mining room": (dict(MINER, orders=5, seconds=240, policy=dict(ALERT, mine=dict(trip=8, room=dict(trip=200)), initiative=dict(idle_seconds=9999), expedition=dict(actions=110)), brews="coal", hoard=40,
        containers={"-3,64,-3": dict(cobblestone=60, torch=64, stone_pickaxe=5, bread=9, oak_log=80)}, blocks={k: v for k, v in STAIRS.items() if not v.endswith("ore")},
        player=miner(dict(told=["Back from the mine", 1], wait=300, say="Agent, go mining"), dict(told=["Back from the mine", 2], wait=300, deep=dict(coal=60), say="Agent, go mining"))), None, None),
    "asks before he uses up the iron": (dict(orders=2, seconds=80, policy=ALERT, stock=dict(stone_pickaxe=1), holds="iron_sword",
        containers={"-3,64,-3": dict(oak_log=16, coal=8, iron_ingot=3, stick=4, crafting_table=1)},
        player=dict(FARMER, script=[dict(say="Agent, this is home"), dict(told=["We have little to make the iron sword", 1], wait=20, say="Agent, make 1 iron sword")])), None, None),
    "climbs out of a pit": (dict(player=dict(at=[14.5, 64, .5], script=[COME]), seconds=80, stock=dict(stone_pickaxe=1),
        blocks={f"{x},{y},{z}": "air" for x in (0, 1, 2) for y in (61, 62, 63) for z in (0, 1)}, start=[.5, 61, .5]), ["coming", "arrived"], True),
    "climbs out of a narrow pit": (dict(player=dict(at=[14.5, 64, .5], script=[COME]), seconds=80, stock=dict(stone_pickaxe=1),
        blocks={f"0,{y},0": "air" for y in (60, 61, 62, 63)}, start=[.5, 60, .5]), ["coming", "arrived"], True),
    "gets down from a tree": (dict(player=dict(at=[14.5, 64, .5], script=[COME]), seconds=80, start=[.5, 68, .5],
        blocks={f"{x},{y},{z}": "oak_leaves" for x in range(-2, 3) for y in (67,) for z in range(-2, 3)} | {f"2,{y},2": "oak_log" for y in (64, 65, 66, 67)}), ["coming", "arrived"], True),
    "gets down from a tree full of vines": (dict(player=dict(at=[14.5, 64, .5], script=[COME]), seconds=80, start=[.51, 68, .7],
        blocks={f"{x},{y},{z}": "oak_leaves" for x in range(-2, 3) for y in (66, 67) for z in range(-2, 3)} | {f"0,{y},0": "vine" for y in (64, 65, 68, 69)}), ["coming", "arrived"], True),
    "digs himself out from under gravel": (dict(orders=1, seconds=40, containers={}, slides=["0,68,0"], slideAfter=30, blocks={f"0,{y},0": "gravel" for y in range(68, 73)},
        player=dict(at=[6.5, 64, .5], script=[dict(COME, wait=60)])), None, True),
    "digs the stairs deeper for diamonds": (dict(MINER, orders=3, seconds=150, policy=dict(SHORT, mine=dict(trip=24, depths=dict(diamond=37, redstone=37))), treasure=dict(diamond=1), unhurt=True,
        containers={"-3,64,-3": dict(cobblestone=30, torch=30, stone_pickaxe=2, iron_pickaxe=1, bread=5)},
        blocks={k: v for k, v in STAIRS.items() if not v.endswith("ore")} | {"32,40,1": "diamond_ore"},
        player=dict(FARMER, script=[*miner()["script"][:2], dict(replies=2, say="Agent, dig the stairs deeper")])), None, None),
    "lava below the stairs": (dict(MINER, orders=3, seconds=150, policy=dict(SHORT, mine=dict(trip=24, depths=dict(diamond=37, redstone=37))), unhurt=True,
        containers={"-3,64,-3": dict(cobblestone=30, torch=30, stone_pickaxe=2, iron_pickaxe=1, bread=5)},
        blocks={k: v for k, v in STAIRS.items() if not v.endswith("ore")} | {f"{x},{y},{z}": "lava" for x in range(30, 34) for y in (39, 40) for z in range(-2, 3)},
        player=dict(FARMER, script=[*miner()["script"][:2], dict(replies=2, say="Agent, dig the stairs deeper")])), None, None),
    "explores a cavern beside the stairs": (dict(MINER, orders=3, seconds=150, policy=dict(SHORT, mine=dict(trip=8)), treasure=dict(raw_iron=2, raw_gold=1), unhurt=True,
        containers={"-3,64,-3": dict(cobblestone=30, torch=30, stone_pickaxe=2, iron_pickaxe=1, iron_helmet=1, iron_ingot=24, crafting_table=1, bread=5)},
        blocks={k: v for k, v in STAIRS.items() if not v.endswith("ore")} | {f"{x},{y},{z}": "air" for x in range(20, 25) for y in range(51, 54) for z in range(1, 24)}
        | {f"{x},{y},{z}": "air" for x in range(25, 44) for y in range(51, 54) for z in range(18, 24)}
        | {"25,52,8": "iron_ore", "44,52,20": "iron_ore", "40,52,24": "gold_ore"},
        player=dict(FARMER, script=[*miner()["script"][:2], dict(replies=2, say="Agent, go spelunking")])), None, None),
    "takes no pickaxe for a sword": (dict(MINER, stock=dict(stone_pickaxe=1), says="stone sword", orders=3, seconds=150, policy=dict(SHORT, mine=dict(trip=8)), treasure=dict(raw_iron=2, raw_gold=1), unhurt=True,
        containers={"-3,64,-3": dict(cobblestone=200, stick=4, torch=30, stone_pickaxe=2, iron_pickaxe=1, iron_helmet=1, iron_ingot=24, crafting_table=1, bread=5)},
        blocks={k: v for k, v in STAIRS.items() if not v.endswith("ore")} | {f"{x},{y},{z}": "air" for x in range(20, 25) for y in range(51, 54) for z in range(1, 24)}
        | {f"{x},{y},{z}": "air" for x in range(25, 44) for y in range(51, 54) for z in range(18, 24)}
        | {"25,52,8": "iron_ore", "44,52,20": "iron_ore", "40,52,24": "gold_ore"},
        player=dict(FARMER, script=[*miner()["script"][:2], dict(replies=2, say="Agent, go spelunking")])), None, None),
    "ordinary mining stays out of the cavern": (dict(MINER, orders=3, seconds=150, policy=dict(SHORT, mine=dict(trip=8)), unsaid="There's iron ore",
        blocks={k: v for k, v in STAIRS.items() if not v.endswith("ore")} | {f"{x},{y},{z}": "air" for x in range(18, 25) for y in range(51, 55) for z in range(1, 7)} | {f"{x},52,7": "iron_ore" for x in range(20, 25)}, player=miner()), None, None),
    "stays out of a cavern full of monsters": (dict(MINER, orders=3, seconds=150, policy=SHORT, unhurt=True, says="in that cave", mobs=[dict(name="creeper", at=[n+.5, 51, 15.5], speed=.1, sighted=True) for n in (21, 22, 23)] + [dict(name="spider", at=[22.5, 51, 14.5], sighted=True)],
        blocks={k: v for k, v in STAIRS.items() if not v.endswith("ore")} | {f"{x},{y},{z}": "air" for x in range(20, 25) for y in range(51, 54) for z in range(1, 24)} | {"25,52,8": "iron_ore"},
        containers={"-3,64,-3": dict(cobblestone=30, torch=30, stone_pickaxe=2, iron_chestplate=1, iron_helmet=1, iron_leggings=1, bread=9)}, player=dict(FARMER, script=[*miner()["script"][:2], dict(replies=2, say="Agent, go spelunking")])), None, None),
    "closes the tunnel when a crowd in the cavern comes after him": (dict(MINER, orders=3, seconds=150, policy=dict(SHORT, mine=dict(trip=8, glimpse=3)), unhurt=True, says="I closed the tunnel", unsaid="breaking through", mobs=[dict(name="zombie", at=[n+.5, 50, 25.5], sighted=True) for n in (19, 20, 21)],
        blocks={k: v for k, v in STAIRS.items() if not v.endswith("ore")} | {f"20,{y},{z}": "air" for y in (50, 51) for z in range(1, 13)} | {f"{x},{y},{z}": "air" for x in range(17, 24) for y in range(50, 53) for z in range(13, 28)} | {"24,51,15": "iron_ore", "21,51,3": "iron_ore"},
        containers={"-3,64,-3": dict(cobblestone=8, cobbled_deepslate=100, torch=30, stone_pickaxe=2, iron_chestplate=1, iron_helmet=1, iron_leggings=1, bread=9)}, player=dict(FARMER, script=[*miner()["script"][:2], dict(replies=2, say="Agent, go spelunking")])), None, None),
    "gets well before he goes on in the cavern": (dict(MINER, orders=3, seconds=170, policy=SHORT, heals=True, treasure=dict(raw_iron=1), mobs=[dict(name="zombie", at=[22.5, 51, 14.5], hurts=4)],
        blocks={k: v for k, v in STAIRS.items() if not v.endswith("ore")} | {f"{x},{y},{z}": "air" for x in range(20, 25) for y in range(51, 54) for z in range(1, 24)} | {"25,52,8": "iron_ore"},
        containers={"-3,64,-3": dict(cobblestone=30, torch=30, stone_pickaxe=2, iron_chestplate=1, iron_helmet=1, iron_leggings=1, bread=9)}, player=dict(FARMER, script=[*miner()["script"][:2], dict(replies=2, say="Agent, go spelunking")])), None, None),
    "a deep cavern is left alone": (dict(MINER, orders=3, seconds=150, policy=dict(SHORT, mine=dict(trip=8, caves=dict(deepest=10))), unhurt=True, unsaid="iron ore",
        blocks={k: v for k, v in STAIRS.items() if not v.endswith("ore")} | {f"{x},{y},{z}": "air" for x in range(20, 25) for y in range(51, 54) for z in range(1, 24)} | {"25,52,8": "iron_ore"},
        containers={"-3,64,-3": dict(cobblestone=30, torch=30, stone_pickaxe=2, iron_chestplate=1, iron_helmet=1, iron_leggings=1, bread=9)}, player=dict(FARMER, script=[*miner()["script"][:2], dict(replies=2, say="Agent, go spelunking")])), None, None),
    # A long, level cave, and a zombie at his heels that he cannot beat. Its bites may not stop him.
    "runs on when he is bitten": (dict(MINER, orders=3, seconds=170, policy=SHORT, unsaid="signing out", mobs=[dict(name="zombie", at=[22.5, 51, 40.5], health=200, hurts=3, speed=.175)],
        blocks={k: v for k, v in STAIRS.items() if not v.endswith("ore")} | {f"{x},{y},{z}": "air" for x in range(20, 25) for y in range(51, 54) for z in range(1, 44)},
        containers={"-3,64,-3": dict(cobblestone=30, torch=30, stone_pickaxe=2, iron_chestplate=1, iron_helmet=1, bread=9)}, player=dict(FARMER, script=[*miner()["script"][:2], dict(replies=2, say="Agent, go spelunking")])), None, None),
    "does not go back by himself after nearly dying": (dict(MINER, orders=3, seconds=60, cut=True, policy=SHORT, 
        blocks={k: v for k, v in STAIRS.items() if not v.endswith("ore")} | {f"{x},{y},{z}": "air" for x in range(20, 25) for y in range(51, 54) for z in range(1, 24)},
        containers={"-3,64,-3": dict(cobblestone=30, torch=30, stone_pickaxe=2, iron_chestplate=1, iron_helmet=1, bread=9)}, player=dict(FARMER, script=[*miner()["script"][:2], dict(replies=2, say="Agent, go spelunking"),
            dict(told=["exploring the caverns", 1], wait=80, mob=dict(name="zombie", at=[22.5, 51, 14.5], hurts=9, speed=.4, health=900))]),
        later=[dict(vanish="zombie"), dict(told=["I nearly died in the caves", 1], wait=200, say="Agent, where are you")], says="I nearly died in the caves", shuns=["Back to work"]), None, None),
    "a zombie in the cavern": (dict(MINER, orders=3, seconds=150, policy=SHORT, mobs=[dict(name="zombie", at=[22.5, 51, 18.5])],
        blocks={k: v for k, v in STAIRS.items() if not v.endswith("ore")} | {f"{x},{y},{z}": "air" for x in range(20, 25) for y in range(51, 54) for z in range(1, 24)} | {"25,52,8": "iron_ore"},
        containers={"-3,64,-3": dict(cobblestone=30, torch=30, stone_pickaxe=2, iron_chestplate=1, iron_helmet=1, bread=9)}, player=dict(FARMER, script=[*miner()["script"][:2], dict(replies=2, say="Agent, go spelunking")])), None, None),
    "a creeper in the cavern": (dict(MINER, orders=3, seconds=150, policy=SHORT, mobs=[dict(name="creeper", at=[22.5, 51, 18.5], speed=.08)],
        blocks={k: v for k, v in STAIRS.items() if not v.endswith("ore")} | {f"{x},{y},{z}": "air" for x in range(20, 25) for y in range(51, 54) for z in range(1, 24)} | {"25,52,8": "iron_ore"},
        containers={"-3,64,-3": dict(cobblestone=30, torch=30, stone_pickaxe=2, iron_chestplate=1, iron_helmet=1, bread=9)}, player=dict(FARMER, script=[*miner()["script"][:2], dict(replies=2, say="Agent, go spelunking")])), None, None),
    "a skeleton in the cavern": (dict(MINER, orders=3, seconds=170, policy=SHORT, heals=True, mobs=[dict(name="skeleton", at=[22.5, 51, 18.5], bow=True, hurts=2, speed=.1)], treasure=dict(raw_iron=1),
        blocks={k: v for k, v in STAIRS.items() if not v.endswith("ore")} | {f"{x},{y},{z}": "air" for x in range(20, 25) for y in range(51, 54) for z in range(1, 24)} | {"25,52,8": "iron_ore"},
        containers={"-3,64,-3": dict(cobblestone=30, torch=30, stone_pickaxe=2, iron_chestplate=1, iron_helmet=1, iron_leggings=1, bread=9)}, player=dict(FARMER, script=[*miner()["script"][:2], dict(replies=2, say="Agent, go spelunking")])), None, None),
    "a cave spider in the cavern": (dict(MINER, orders=3, seconds=170, policy=SHORT, heals=True, mobs=[dict(name="cave_spider", at=[22.5, 51, 18.5], health=12, hurts=2, speed=.14)],
        blocks={k: v for k, v in STAIRS.items() if not v.endswith("ore")} | {f"{x},{y},{z}": "air" for x in range(20, 25) for y in range(51, 54) for z in range(1, 24)} | {"25,52,8": "iron_ore"}, treasure=dict(raw_iron=1),
        containers={"-3,64,-3": dict(cobblestone=30, torch=30, stone_pickaxe=2, iron_chestplate=1, iron_helmet=1, bread=9)}, player=dict(FARMER, script=[*miner()["script"][:2], dict(replies=2, say="Agent, go spelunking")])), None, None),
    "three cave spiders in the cavern": (dict(MINER, orders=3, seconds=150, policy=SHORT, unhurt=True, mobs=[dict(name="cave_spider", at=[n+.5, 51, 18.5], health=12, hurts=2, speed=.14, sighted=True) for n in (21, 22, 23)],
        blocks={k: v for k, v in STAIRS.items() if not v.endswith("ore")} | {f"{x},{y},{z}": "air" for x in range(20, 25) for y in range(51, 54) for z in range(1, 24)} | {"25,52,8": "iron_ore"},
        containers={"-3,64,-3": dict(cobblestone=30, torch=30, stone_pickaxe=2, iron_chestplate=1, iron_helmet=1, bread=9)}, player=dict(FARMER, script=[*miner()["script"][:2], dict(replies=2, say="Agent, go spelunking")])), None, None),
    "closes the stairs behind him and opens them on the next trip": (dict(MINER, orders=4, seconds=190, policy=SHORT, heals=True, treasure=dict(raw_iron=1), says="I closed the tunnel",
        mobs=[dict(name="cave_spider", at=[n+.5, 51, 22.5], health=12, hurts=2, speed=.14, strays=True) for n in (21, 22, 23)],
        blocks={k: v for k, v in STAIRS.items() if not v.endswith("ore")} | {f"{x},{y},{z}": "air" for x in range(20, 25) for y in range(51, 54) for z in range(1, 24)} | {"23,48,-1": "iron_ore"},
        containers={"-3,64,-3": dict(cobblestone=30, torch=30, stone_pickaxe=3, iron_chestplate=1, iron_helmet=1, bread=9)},
        player=dict(FARMER, script=[*miner()["script"][:2], dict(replies=2, say="Agent, go spelunking"), dict(told=["Back from the mine", 1], wait=300, say="Agent, go mining")])), None, None),
    "keeps away from a nest of cave spiders": (dict(MINER, orders=3, seconds=150, policy=SHORT, unhurt=True, treasure=dict(raw_iron=1),
        blocks={k: v for k, v in STAIRS.items() if not v.endswith("ore")} | {f"{x},{y},{z}": "air" for x in range(20, 25) for y in range(51, 54) for z in range(1, 44)} | {"25,52,8": "iron_ore", "25,52,36": "gold_ore", "22,51,38": "spawner"},
        containers={"-3,64,-3": dict(cobblestone=30, torch=30, stone_pickaxe=2, iron_chestplate=1, iron_helmet=1, bread=9)}, player=dict(FARMER, script=[*miner()["script"][:2], dict(replies=2, say="Agent, go spelunking")])), None, None),
    "a lit nest of cave spiders in the cavern is no danger": (dict(MINER, orders=3, seconds=150, policy=SHORT, unhurt=True, treasure=dict(raw_iron=2), says="is well lit",
        blocks={k: v for k, v in STAIRS.items() if not v.endswith("ore")} | {f"{x},{y},{z}": "air" for x in range(20, 25) for y in range(51, 54) for z in range(1, 44)} | {"25,52,8": "iron_ore", "25,52,36": "iron_ore", "22,51,38": "spawner"} | {k: "torch" for k in ("20,51,38", "24,51,38", "22,51,35", "22,51,41")},
        containers={"-3,64,-3": dict(cobblestone=30, torch=30, stone_pickaxe=2, iron_chestplate=1, iron_helmet=1, bread=9)}, player=dict(FARMER, script=[*miner()["script"][:2], dict(replies=2, say="Agent, go spelunking")])), None, None),
    # While he is in another cavern the owner lights the spawner. He learns it on the way out, and then there is more to see.
    "turns back when the nest turns out to be lit": (dict(MINER, orders=5, seconds=280, policy=dict(SHORT, mine=dict(trip=24, room=dict(trip=24))), says="There's more to see",
        blocks={k: v for k, v in STAIRS.items() if not v.endswith("ore")} | {f"{x},{y},{z}": "air" for x in range(20, 25) for y in range(51, 54) for z in range(1, 44)} | {"25,52,36": "iron_ore", "22,51,28": "spawner"}
        | {f"{x},{y},{z}": "air" for x in range(20, 32) for y in range(44, 49) for z in range(-32, -21)} | {"28,45,-33": "iron_ore"},
        containers={"-3,64,-3": dict(cobblestone=90, torch=60, stone_pickaxe=5, bread=9, oak_log=80, coal=60, charcoal=12)},
        player=miner(dict(told=["Back from the mine", 1], wait=300, say="Agent, go mining"), dict(told=["Back from the mine", 2], wait=100, say="Agent, go spelunking"),
            dict(told=["There is a cave behind this. I'm breaking through,", 1], wait=60, lay={k: "torch" for k in ("20,51,28", "24,51,28", "22,51,25", "22,51,31")}))), None, None),
    "finds a way out of trouble by himself": (dict(MINER, orders=3, seconds=110, then=40, cut=True, policy=dict(ALERT, mine=dict(trip=8), initiative=dict(idle_seconds=1, check_minutes=.005, priority=["mine"])), player=miner(), strayed=dict(at=[24.5, 47, .5], blocks=dict.fromkeys(RUBBLE, "stone")),
        says="I learned something: when I'm stuck like that, it helps to climb out of the mine", later=[dict(told=["I couldn't get out of the mine", 3], lay=dict.fromkeys(RUBBLE, "air")), dict(wait=999999, say="Agent, stop")]), None, None),
    "does what the other one has found out": (dict(MINER, orders=3, seconds=110, then=40, cut=True, policy=dict(ALERT, mine=dict(trip=8), initiative=dict(idle_seconds=1, check_minutes=.005, priority=["mine"])), player=miner(), strayed=dict(at=[24.5, 47, .5], blocks=dict.fromkeys(RUBBLE, "stone")), taught={"mine_trapped": {"climb_out": dict(worked=["Eve"], failed=[])}},
        says="Good to know from Eve, this helps here: climb out of the mine", unsaid="This leads nowhere", later=[dict(told=["I couldn't get out of the mine", 1], lay=dict.fromkeys(RUBBLE, "air")), dict(wait=999999, say="Agent, stop")]), None, None),
    "signed out in the middle of a dig": (dict(MINER, orders=3, seconds=110, policy=SHORT, player=miner(), strayed=dict(at=[26.5, 44, -15.5], blocks={f"26,{y},{-z}": "air" for y in (44, 45) for z in range(1, 17)}),
        says="I'm home", shuns=["over the water"], later=[dict(say="Agent, go home", wait=20)]), None, None),
    "breaks through to a cavern": (dict(MINER, orders=4, seconds=190, policy=dict(SHORT, mine=dict(trip=24)), treasure=dict(raw_iron=1), unhurt=True,
        containers={"-3,64,-3": dict(cobblestone=30, torch=40, stone_pickaxe=3, bread=9)},
        blocks={k: v for k, v in STAIRS.items() if not v.endswith("ore")} | {f"{x},{y},{z}": "air" for x in range(20, 44) for y in range(44, 49) for z in range(-22, -9)}
        | {"30,45,-23": "iron_ore"},
        player=miner(dict(told=["Back from the mine", 1], wait=300, say="Agent, go spelunking"))), None, None),
    "ore for an order comes from the mine": (dict(MINER, orders=3, policy=SHORT, player=dict(FARMER, script=[*miner()["script"][:2],
        dict(replies=2, say="Agent, get 2 raw iron")])),
        ["settled", "Hermione noted", "getting", "Hermione counting", "withdrew", "descending", "ascending", "mined", "returned"], None),
    "searches the land when the mine has none": (dict(MINER, orders=3, policy=dict(SHORT, expedition=dict(NEARBY["expedition"], step=40, actions=45)), player=dict(FARMER, script=[*miner()["script"][:2],
        dict(replies=2, say="Agent, get coal")])),
        ["settled", "Hermione noted", "getting", "Hermione counting", "withdrew", "descending", "Magellan tunnel", "ascending", "mined", "returned", "searching*", "weary"], None),
    "mine coal is a trip to the mine": (dict(MINER, orders=3, policy=SHORT, blocks={k: v for k, v in STAIRS.items() if not v.endswith("ore")} | {"20,52,1": "coal_ore"}, treasure=dict(coal=1),
        player=dict(FARMER, script=[*miner()["script"][:2], dict(replies=2, say="Agent mine coal")])), None, None),
    "make iron armor makes what is missing and puts it on": (dict(orders=2, seconds=110, policy=dict(ALERT, initiative=dict(idle_seconds=9999)), blocks={"3,64,3": "crafting_table"},
        containers={"-3,64,-3": dict(iron_ingot=24, iron_boots=1, oak_log=4, bread=5)}, player=dict(FARMER, script=[dict(say="Agent, this is home"), dict(replies=1, say="Agent, make iron armor")]), says="I'm wearing 1 iron helmet, 1 iron chestplate, 1 iron leggings, 1 iron boots"), None, None),
    "mine cobblestone is not": (dict(MINER, orders=3, policy=SHORT, unsaid="mine.", player=dict(FARMER, script=[*miner()["script"][:2], dict(replies=2, say="Agent, mine cobblestone")])), None, None),
    "a sword from the mine": (dict(MINER, orders=3, policy=SHORT, stock={}, holds="iron_sword", containers={"-3,64,-3": dict(cobblestone=30, torch=20, stone_pickaxe=2, bread=5, oak_log=12)},
        player=dict(FARMER, script=[*miner()["script"][:2], dict(replies=2, say="Agent, make an iron sword")])), None, None),
    "a new order goes before an old one": (dict(orders=3, policy=dict(EAGER, expedition=dict(NEARBY["expedition"], step=40, actions=45)), stock=dict(oak_log=4),
        player=dict(at=[2.5, 64, .5], script=[dict(say="Agent, get wool"), dict(told=["Back to work", 1], wait=60, say="Agent, make a crafting table")])), None, None),
    "takes the ore in the corner of a tunnel": (dict(MINER, orders=3, policy=SHORT, blocks={k: v for k, v in STAIRS.items() if not v.endswith("ore")} | {"25,46,-4": "iron_ore", "27,46,-6": "iron_ore", "26,46,-7": "iron_ore"},
        player=miner()), [*OUTSET, "Magellan tunnel", "ascending", "mined", "returned"], None),
    "makes charcoal when there is no coal": (dict(orders=2, seconds=90, policy=ALERT, holds="charcoal", containers={"-3,64,-3": dict(oak_log=30, cobblestone=8)}, stock=dict(crafting_table=1, stone_pickaxe=1, iron_sword=1),
        player=dict(FARMER, script=[dict(say="Agent, this is home"), dict(replies=1, say="Agent, make 10 charcoal")])),
        ["settled", "Hermione counting", "Caesar supplied", "withdrew", "smelting", "smelting", "made"], None),
    "charcoal from his own trees": (dict(orders=2, seconds=110, policy=ALERT, holds="charcoal", trees=[[0, -16], [0, -12], [0, 12], [0, 16], [4, -16]], containers={"-3,64,-3": dict(cobblestone=40, bread=20, oak_log=1)},
        stock=dict(crafting_table=1, stone_pickaxe=1, iron_sword=1), player=farmhand()),
        ["settled", "Hermione counting", "withdrew", "Caesar idea_make", "Caesar needs", "withdrew", "Caesar supplied", "smelting", "made"], None),
    "charcoal from no trees of his own": (dict(orders=2, seconds=90, policy=ALERT, trees=[[14, 0], [14, 5], [14, -5], [19, 0]], containers={"-3,64,-3": dict(cobblestone=40, bread=20, oak_log=1)},
        stock=dict(crafting_table=1, stone_pickaxe=1, iron_sword=1), player=farmhand()), ["settled", "Hermione counting", "withdrew", "Caesar idea_make", "Caesar needs", "withdrew", "stuck"], None),
    "torches from charcoal": (dict(stock=dict(charcoal=1, stick=1), holds="torch", player=dict(at=[2.5, 64, .5], script=[dict(say="Agent, make 4 torches")])), ["Caesar supplied", "made"], None),
    "charcoal in the mining room": (dict(MINER, orders=4, seconds=150, policy=dict(SHORT, mine=dict(trip=8, room=dict(trip=24))), holds="torch",
        containers={"-3,64,-3": dict(cobblestone=60, torch=16, stone_pickaxe=3, bread=9, oak_log=120)}, brews="charcoal",
        player=miner(dict(told=["Back from the mine", 1], wait=300, say="Agent, go mining"))), None, None),
    "goes on after an action failed badly": (dict(MINER, orders=3, policy=SHORT, fault="stone", player=miner()),
        [*OUTSET, "Magellan tunnel", "Cortes tunnel", "ascending", "mined", "returned"], None),
    # The bag is full, and the owner has put the chest somewhere else since Hermione looked into it.
    "full bag and the chest was moved": (dict(orders=3, seconds=110, stock=BAG, containers={"-3,64,-3": dict(oak_planks=2, stick=1, cobblestone=9)},
        player=dict(FARMER, script=[dict(say="Agent, this is home"), dict(say="Agent, take stock", replies=1),
            dict(moved={"-3,64,-3": "-3,64,3"}, told=["Hermione: We have", 1]), dict(say="Agent, make 2 stone pickaxes", told=["Hermione: We have", 1])])),
        None, None),
    "steps down from a chest": (dict(orders=1, start=[-5.5, 64.875, -5.5], containers={"-6,64,-6": {}, "-7,64,-6": {}, "-6,64,-7": {}, "-5,64,-6": {}, "-6,64,-5": {}},
        player=dict(at=[2.5, 64, 2.5], script=[dict(say="Agent, come here")])), None, None),
    "a creeper while he stands on a chest": (dict(start=[-5.5, 64.875, -5.5], containers={"-6,64,-6": {}}, mobs=[dict(name="creeper", at=[4.5, 64, -5.5], speed=.08)],
        player=dict(at=[-14.5, 64, 6.5], script=[dict(COME, replies=2)])), None, None),
    "no mine yet": (dict(containers={"-3,64,-3": {}}, player=farmhand(("where is the mine", 1))), None, None),
    "cooks raw meat by himself": (dict(orders=2, seconds=80, policy=ALERT, containers={"-3,64,-3": dict(oak_log=20, coal=8, cobblestone=8, mutton=3)}, stock=dict(stone_pickaxe=1, iron_sword=1, crafting_table=1, bread=4), holds="cooked_mutton",
        player=farmhand()), None, None),
    "no grown trees to harvest": (dict(orders=2, containers={"-3,64,-3": {}}, player=farmhand(("cut down the trees", 1))), ["settled", "farming", "ungrown"], None),
    "notes a place far off": (dict(orders=2, player=dict(at=[90.5, 64, .5], script=[dict(say="Hermoine mark my location as a spider spawner"), dict(say="Hermione make -73, 36,-650 as a cave", replies=1)])),
        ["Hermione noted", "Hermione noted"], None),
    "plants one kind of tree": (dict(orders=4, seconds=80, containers={"-3,64,-3": dict(oak_sapling=6, spruce_sapling=2)}, player=farmhand(("take stock", 1), ("plant dark oak", 3), ("plant spruce", 4)),
        says="I planted 2", treasure=dict(oak_sapling=6)), None, None),
    "no saplings to plant": (dict(orders=2, containers={"-3,64,-3": {}}, player=farmhand(("plant trees", 1))), ["settled", "farming", "saplingless"], None),
    "plants trees by himself": (dict(orders=2, seconds=80, policy=ALERT, containers={"-3,64,-3": dict(oak_log=16, coal=8)}, stock=dict(oak_sapling=2, stone_pickaxe=1, iron_sword=1),
        planted="oak_sapling", player=farmhand()), None, None),
    "has had enough of farming": (dict(orders=2, seconds=60, policy=dict(ALERT, timing=dict(least=.01, work=dict(farm=dict(minutes=.05))), interests=dict(farming=.2)), containers={"-3,64,-3": dict(oak_log=16, coal=8)},
        stock=dict(stone_pickaxe=1, iron_sword=1), blocks=plot(lambda x, z: "wheat:7"), player=farmhand(), says="enough farming for me"), None, None),
    "gets well after he had to sign out": (dict(orders=2, seconds=80, returning=True, health=11, food=16, heals=True, policy=dict(ALERT, comeback=dict(heal_minutes=60)), containers={"-3,64,-3": dict(oak_log=16, coal=8)},
        stock=dict(stone_pickaxe=1, iron_sword=1, bread=5), blocks=plot(lambda x, z: "wheat:7"), player=farmhand(), says="I'll work on the farm"), None, None),
    "does not work while he is badly hurt": (dict(orders=2, seconds=60, returning=True, health=11, policy=dict(ALERT, initiative=dict(idle_seconds=1), comeback=dict(heal_minutes=60)), containers={"-3,64,-3": dict(oak_log=16, coal=8)},
        stock=dict(stone_pickaxe=1, iron_sword=1, bread=5), blocks=plot(lambda x, z: "wheat:7"), player=dict(FARMER, script=[dict(say="Agent, this is home"), dict(told=["This is home", 1], wait=30000, say="Agent, this is home")]), says="I'll eat and get well", unsaid="work on the farm"), None, None),
    "farms to the end for the owner": (dict(orders=2, seconds=80, policy=dict(ALERT, initiative=dict(idle_seconds=30), timing=dict(least=.01, work=dict(farm=dict(minutes=.05))), interests=dict(farming=.2)), containers={"-3,64,-3": {}},
        blocks=plot(lambda x, z: "wheat:7"), player=farmhand(("work on the farm", 1)), says="Done with the wheat: 64 cut, 64 planted"), None, None),
    "finds the farm by himself": (dict(orders=3, seconds=110, policy=ALERT, containers={"-3,64,-3": dict(oak_log=16, coal=8)}, stock=dict(stone_pickaxe=1, iron_sword=1),
        blocks=plot(lambda x, z: "wheat:7" if x == 4 else "wheat:3"), player=farmhand(("where are you", 1))),
        ["settled", "whereabouts", "Hermione counting", "Caesar idea_farm", "farming", "farmed", "returned"], None),
    # He fills the furnace, does something else, and comes back for the ingots. The second furnace he makes stays free for cooking.
    "smelts copper when he is told to": (dict(orders=3, seconds=100, policy=dict(ALERT, smelting=dict(seconds=2), initiative=dict(idle_seconds=3, priority=["tidy"])), blocks={"3,64,-3": "furnace"},
        containers={"-3,64,-3": dict(raw_copper=5, raw_iron=5, coal=70)}, chest={"-3,64,-3": dict(copper_ingot=5, raw_iron=5, coal=69)}, stock=dict(stone_pickaxe=1), player=farmhand(("smelt the copper", 1))),
        ["settled", "Hermione counting", "withdrew", "stoked", "smelted"], None),
    "smelts by himself, out of blocks": (dict(orders=4, seconds=150, policy=dict(ALERT, smelting=dict(seconds=2, least=6), initiative=dict(idle_seconds=3, every_minutes=0, priority=["smelt"])), blocks={"3,64,-3": "furnace"},
        containers={"-3,64,-3": dict(raw_iron_block=1, coal_block=8, cobblestone=40, oak_log=4)}, stock=dict(stone_pickaxe=1), player=farmhand(("take stock", 1))), None, None),
    "puts his diamonds away before he goes mining": (dict(MINER, orders=3, stock=dict(iron_sword=1, diamond=3), treasure=dict(diamond=3), policy=SHORT, player=miner()), None, None),
    "leaves alone what others smelt": (dict(orders=2, seconds=80, blocks={"-3,64,3": "crafting_table", "3,64,-3": "furnace"}, furnace=dict(input=dict(name="beef", count=3)),
        containers={"-3,64,-3": dict(raw_iron=9, coal=70)}, stock=dict(stone_pickaxe=1), player=farmhand(("smelt iron", 1))), None, None),
    "uses a furnace that runs by itself": (dict(orders=3, seconds=150, policy=dict(ALERT, smelting=dict(seconds=1), initiative=dict(idle_seconds=3, priority=["tidy"])), blocks=TOWER | {"3,64,-3": "furnace"}, signs=LABELS,
        smelter=dict(ore="7,68,6", fuel="8,67,6", smelted="7,64,6"), containers={"-3,64,-3": dict(raw_copper=20, raw_iron=12, coal=120, egg=3), "7,68,6": {}, "8,67,6": {}, "7,64,6": dict(gold_ingot=14)},
        treasure=dict(copper_ingot=20, iron_ingot=12, gold_ingot=14), chest={"7,68,6": {}, "7,64,6": {}}, stock=dict(stone_pickaxe=1), player=farmhand(("smelt everything", 1)), says="ingot out of the furnaces"), None, None),
    "walks around such a furnace to the chest on top": (dict(orders=3, seconds=150, policy=dict(ALERT, smelting=dict(seconds=1), initiative=dict(idle_seconds=3, priority=["tidy"])), blocks=BEHIND | {"3,64,-3": "furnace"}, signs=LABELS_BEHIND,
        smelter=dict(ore="7,68,6", fuel="6,67,6", smelted="7,64,6"), containers={"-3,64,-3": dict(raw_copper=20, raw_iron=12, coal=120, egg=3), "7,68,6": {}, "6,67,6": {}, "7,64,6": dict(gold_ingot=14)},
        treasure=dict(copper_ingot=20, iron_ingot=12, gold_ingot=14), chest={"7,68,6": {}, "7,64,6": {}}, stock=dict(stone_pickaxe=1), player=farmhand(("smelt everything", 1)), says="ingot out of the furnaces"), None, None),
    "says that it cannot fill such a furnace": (dict(orders=2, seconds=100, policy=dict(ALERT, smelting=dict(seconds=1), initiative=dict(idle_seconds=3, priority=["tidy"])), blocks=BEHIND | {"7,69,6": "stone"} | {"3,64,-3": "furnace"}, signs=LABELS_BEHIND,
        smelter=dict(ore="7,68,6", fuel="6,67,6", smelted="7,64,6"), containers={"-3,64,-3": dict(raw_copper=20, raw_iron=12, coal=120, egg=3), "7,68,6": {}, "6,67,6": {}, "7,64,6": dict(gold_ingot=14)},
        treasure=dict(raw_copper=20, raw_iron=12, gold_ingot=14), chest={"7,68,6": {}, "7,64,6": {}}, stock=dict(stone_pickaxe=1), player=farmhand(("smelt everything", 1)), says="I can't get metal and coal"), None, None),
    "feeds such a furnace from blocks of coal": (dict(orders=3, seconds=150, policy=dict(ALERT, smelting=dict(seconds=1), initiative=dict(idle_seconds=3, priority=["tidy"])), blocks=TOWER | {"3,64,-3": "furnace"}, signs=LABELS,
        smelter=dict(ore="7,68,6", fuel="8,67,6", smelted="7,64,6"), containers={"-3,64,-3": dict(raw_copper=20, raw_iron=12, coal_block=14, egg=3), "7,68,6": {}, "8,67,6": {}, "7,64,6": dict(gold_ingot=14)},
        treasure=dict(copper_ingot=20, iron_ingot=12, gold_ingot=14), chest={"7,68,6": {}, "7,64,6": {}}, stock=dict(stone_pickaxe=1), player=farmhand(("smelt everything", 1)), says="ingot out of the furnaces"), None, None),
    "leaves the chests of such a furnace alone": (dict(orders=2, seconds=100, policy=dict(ALERT, chests=dict(settled=0)), blocks=TOWER, signs=LABELS,
        containers={"-3,64,-3": dict(egg=3), "7,68,6": {}, "8,67,6": dict(wheat_seeds=90), "7,64,6": dict(cobblestone=90), "6,64,-3": dict(wheat_seeds=90)},
        chest={"7,68,6": {}, "8,67,6": dict(wheat_seeds=90), "7,64,6": dict(cobblestone=90)}, stock=dict(stone_pickaxe=1), player=farmhand(("sort the chests", 1))), None, None),
    "nothing to smelt": (dict(orders=2, blocks={"3,64,-3": "furnace"}, containers={"-3,64,-3": {}}, player=farmhand(("smelt", 1))), None, None),
    "presses what there is a lot of": (dict(orders=2, seconds=80, policy=ALERT, containers={"-3,64,-3": dict(oak_log=16, coal=250)}, chest={"-3,64,-3": dict(oak_log=15, coal=7, coal_block=27)},
        stock=dict(stone_pickaxe=1, iron_sword=1), player=farmhand()), None, None),
    "presses at the table he has, far from the chest": (dict(orders=3, seconds=80, blocks={"-3,64,3": "crafting_table"}, containers={"9,64,-3": dict(coal=250)}, chest={"9,64,-3": dict(coal=7, coal_block=27)},
        stock=dict(stone_pickaxe=1, oak_planks=8), player=farmhand(("make a chest", 1), ("compress everything", 2))), None, None),
    "gathers what fills many chests in one of its own": (dict(orders=2, seconds=110, policy=ALERT, blocks={"-3,64,3": "crafting_table"}, doubles=1,
        containers={"-3,64,-3": dict(oak_log=16, cobblestone=1100, egg=3, coal=8), "6,64,-3": dict(cobblestone=200, egg=2)}, wrote=["Cobblestone"], chest={"-3,64,-3": dict(oak_log=10, oak_sign=2, egg=3, coal=8), "6,64,-3": dict(egg=2)}, treasure=dict(cobblestone=1288),
        stock=dict(stone_pickaxe=1, iron_sword=1), player=farmhand()), None, None),
    "sorts when he is told to": (dict(orders=2, seconds=80, blocks={"-3,64,3": "crafting_table"}, doubles=1, containers={"-3,64,-3": dict(oak_log=16, wheat_seeds=1050, egg=3)},
        wrote=["Wheat seeds"], chest={"-3,64,-3": dict(oak_log=10, oak_sign=2, egg=3)}, treasure=dict(wheat_seeds=1050), stock=dict(stone_pickaxe=1), player=farmhand(("sort the chests", 1))),
        ["settled", "Hermione counting", "withdrew", "allotted", "withdrew", "withdrew", "labelled", "sorted"], None),
    "leaves a private chest alone": (dict(orders=4, seconds=80, blocks={"-3,64,3": "crafting_table"}, containers={"-3,64,-3": dict(oak_log=16, egg=3), "6,64,-3": dict(cobblestone=1100, bread=5)},
        chest={"-3,64,-3": dict(oak_log=16, egg=3), "6,64,-3": dict(cobblestone=1100, bread=5)}, stock=dict(stone_pickaxe=1), player=dict(FARMER, script=[dict(say="Agent, this is home"),
        dict(say="Agent, what do we have", replies=1), dict(signs={"6,64,-2": dict(facing="south", text="Private!")}, say="Agent, sort the chests", replies=3, wait=20),
        dict(say="Hermione, how much cobblestone do we have", replies=4)])), ["settled", "Hermione counting", "Hermione owned", "Hermione unsorted", "Hermione unheld"], None),
    "gets off a pumpkin between its stems": (dict(start=[.5, 65, .5], blocks={f"{x},63,{z}": "farmland" for x in range(-2, 3) for z in range(-2, 3) if (x, z) != (0, 0)} | {f"{x},64,{z}": "pumpkin_stem" for x in range(-2, 3) for z in range(-2, 3)}
        | {"0,64,0": "pumpkin", "1,64,0": "attached_pumpkin_stem:2", "-1,64,0": "attached_pumpkin_stem:3", "0,64,1": "attached_pumpkin_stem:0", "0,64,-1": "attached_pumpkin_stem:1"},
        player=dict(at=[8.5, 64, .5], script=[COME])), ["coming", "arrived"], True),
    "a pumpkin grows where he stands": (dict(start=[.5, 64, .5], blocks={"-1,63,0": "farmland", "0,64,0": "pumpkin", "-1,64,0": "attached_pumpkin_stem:3"}, player=dict(at=[8.5, 64, .5], script=[COME])), ["coming", "coming", "arrived"], True),
    "goes by the signs at the chests": (dict(orders=2, seconds=80, signs={"-3,64,-2": dict(facing="south", text="Wheat Seeds"), "7,64,-3": dict(facing="east", text="unsorted"), "0,64,-5": dict(facing="south", text="shinies")},
        containers={"-3,64,-3": dict(dirt=70, wheat_seeds=5), "6,64,-3": {}, "0,64,-6": dict(wheat_seeds=200, egg=3)},
        chest={"-3,64,-3": dict(wheat_seeds=205), "6,64,-3": dict(dirt=70), "0,64,-6": dict(egg=3)}, stock=dict(stone_pickaxe=1), player=farmhand(("sort the chests", 1))), None, None),
    "sorts into groups, and empties the unsorted chest": (dict(orders=2, seconds=100, signs={"-3,64,-2": dict(facing="south", text="unsorted"), "0,64,-5": dict(facing="south", text="seeds"), "3,64,-5": dict(facing="south", text="Wheat and hay"),
        "7,64,-3": dict(facing="east", text="Blocks"), "7,64,0": dict(facing="east", text="food"), "7,64,3": dict(facing="east", text="cobblestone")},
        containers={"-3,64,-3": dict(wheat_seeds=5, beetroot_seeds=2, wheat=3, hay_block=1, granite=4, cobblestone=9, bread=2, string=1), "0,64,-6": dict(cobblestone=70), "3,64,-6": {}, "6,64,-3": dict(cobblestone=6), "6,64,0": {}, "6,64,3": {}},
        chest={"-3,64,-3": dict(string=1), "0,64,-6": dict(wheat_seeds=5, beetroot_seeds=2), "3,64,-6": dict(wheat=3, hay_block=1), "6,64,-3": dict(granite=4), "6,64,0": dict(bread=2), "6,64,3": dict(cobblestone=85)},
        stock=dict(stone_pickaxe=1), player=farmhand(("sort the chests", 1))), None, None),
    "sorts into chests that stand on each other": (dict(orders=2, seconds=90, signs={f"7,{y},-3": dict(facing="east", text="Cobblestone") for y in (64, 65, 66)}, containers={"-3,64,-3": dict(cobblestone=300, egg=3)} | {f"6,{y},-3": {} for y in (64, 65, 66)},
        chest={"-3,64,-3": dict(egg=3)}, treasure=dict(cobblestone=300), stock=dict(stone_pickaxe=1), player=farmhand(("sort the chests", 1))), None, None),
    # The second chest does not open when he comes to take something out, as with a bag that is too full.
    "puts away what he has when the next chest does not open": (dict(orders=2, seconds=90, signs={"7,64,3": dict(facing="east", text="blocks")}, jam={"6,64,-3": 2},
        containers={"-3,64,-3": dict(granite=100, egg=3), "6,64,-3": dict(dirt=70), "6,64,3": {}}, chest={"-3,64,-3": dict(egg=3), "6,64,-3": {}, "6,64,3": dict(granite=100, dirt=70)},
        stock=dict(stone_pickaxe=1), player=farmhand(("sort the chests", 1))), None, None),
    # He makes a chest for the seeds. Then the owner puts up a sign for them somewhere else.
    "a sign goes before the chest he made": (dict(orders=3, seconds=110, containers={"-3,64,-3": dict(wheat_seeds=1050, kelp=5, egg=3), "6,64,3": {}, "6,64,4": {}, "6,64,-3": {}, "0,64,-6": {}}, halves={"6,64,4": "6,64,3"},
        chest={"-3,64,-3": dict(egg=3), "6,64,3": {}, "6,64,-3": dict(wheat_seeds=1050), "0,64,-6": dict(kelp=5)}, stock=dict(stone_pickaxe=1), player=dict(FARMER, script=[dict(say="Agent, this is home"),
        dict(say="Agent, sort the chests", replies=1), dict(signs={"7,64,-3": dict(facing="east", text="Seeds"), "0,64,-5": dict(facing="south", text="Plants")}, told=["I sorted", 1], say="Agent, sort the chests")])), None, None),
    "reaches the third chest of a pile": (dict(orders=2, seconds=90, signs={"7,64,-3": dict(facing="east", text="dirt"), "7,65,-3": dict(facing="east", text="egg"), "7,66,-3": dict(facing="east", text="Cobblestone"), "7,67,-3": dict(facing="east", text="kelp")},
        containers={"-3,64,-3": dict(cobblestone=300, kelp=3)} | {f"6,{y},-3": {} for y in (64, 65, 66, 67)}, chest={"-3,64,-3": {}, "6,66,-3": dict(cobblestone=300), "6,67,-3": dict(kelp=3)}, stock=dict(stone_pickaxe=1), player=farmhand(("sort the chests", 1))), None, None),
    "picks up chests without a sign": (dict(orders=2, seconds=100, policy=dict(ALERT, chests=dict(settled=0)), signs={"7,64,-3": dict(facing="east", text="Unsorted"), "7,64,0": dict(facing="east", text="wheat seeds")},
        containers={"-3,64,-3": dict(egg=3, kelp=5), "6,64,-3": dict(bone=2), "6,64,0": {}, "6,64,3": {}, "6,64,4": {}}, halves={"6,64,4": "6,64,3"}, doubles=0, gone=["-3,64,-3", "6,64,3", "6,64,4"],
        chest={"6,64,-3": dict(bone=2, egg=3, kelp=5, chest=3), "6,64,0": {}}, stock=dict(stone_pickaxe=1), player=farmhand(("sort the chests", 1))), None, None),
    "another chest like a full one": (dict(orders=2, seconds=140, policy=dict(ALERT, chests=dict(settled=0)), signs={"7,64,-3": dict(facing="east", text="Blocks")}, blocks={"-3,64,3": "crafting_table"},
        containers={"-3,64,-3": dict(egg=3, granite=70, chest=2, oak_log=9), "6,64,-3": dict(dirt=960, andesite=768)}, chest={"6,64,-3": dict(dirt=960, andesite=768)}, holds="stone_pickaxe",
        doubles=1, wrote=["Blocks", "Blocks"], stock=dict(stone_pickaxe=1), player=farmhand(("sort the chests", 1))), None, None),
    "no wood for another chest": (dict(orders=2, seconds=90, signs={"7,64,-3": dict(facing="east", text="Unsorted")}, containers={"-3,64,-3": dict(egg=3), "6,64,-3": dict(dirt=960, andesite=768)},
        chest={"-3,64,-3": dict(egg=3), "6,64,-3": dict(dirt=960, andesite=768)}, wrote=["Unsorted"], stock=dict(stone_pickaxe=1), player=farmhand(("sort the chests", 1))), None, None),
    "sets up the closet": (dict(orders=2, seconds=230, policy=dict(ALERT, closet=dict(high=2, batch=2, order=[["stones"], ["seeds"], ["unsorted"]])), blocks=CLOSET,
        marks=[dict(name="closet", position=[46, 66, -3], sign=True)], signs={"46,66,-3": dict(facing="south", text="Closet")}, containers={"-3,64,-3": dict(oak_log=40, cobblestone=3900, wheat_seeds=300, egg=3)}, doubles=4,
        wrote=["Closet", "Seeds", "Stones", "Stones", "Unsorted"], stock=dict(stone_pickaxe=1), player=farmhand(("set up the closet", 1))), None, None),
    "moves into the closet": (dict(orders=2, seconds=230, policy=dict(ALERT, chests=dict(settled=0), closet=dict(high=2, order=[["stones"], ["seeds"], ["unsorted"]])), blocks=CLOSET,
        marks=[dict(name="closet", position=[46, 66, -3], sign=True)],
        signs={"46,66,-3": dict(facing="south", text="Closet"), "-3,64,-2": dict(facing="south", text="Wheat seeds"), "7,64,3": dict(facing="east", text="Private"), "7,64,-3": dict(facing="east", text="Cobblestone"), "7,65,-3": dict(facing="east", text="Cobblestone")},
        containers={"-3,64,-3": dict(wheat_seeds=300, egg=3), "6,64,3": dict(diamond=5), "6,64,-3": dict(cobblestone=900), "6,65,-3": dict(cobblestone=700, oak_log=40), "0,64,-5": {}},
        treasure=dict(wheat_seeds=300, cobblestone=1600, egg=3, diamond=5), wrote=["Closet", "Private", "Seeds", "Stones", "Unsorted"], doubles=3, gone=("-3,64,-3", "6,64,-3", "6,65,-3", "0,64,-5"), stock=dict(stone_pickaxe=1), player=farmhand(("set up the closet", 1)), says="Everything at home has moved"), None, None),
    "another chest in the closet when one is full": (dict(FITTED, orders=2, seconds=110, policy=dict(ALERT, chests=dict(settled=0), closet=dict(high=2, more=[])), doubles=3,
        containers={"-3,64,-3": dict(chest=2, oak_sign=1, egg=9), "43,64,-6": {}, "43,64,-7": {}, "43,64,-9": {}, "43,64,-10": dict(dirt=640, gravel=640, flint=640, string=640, bone=640, sand=256)},
        treasure=dict(dirt=640, gravel=640, flint=640, string=640, bone=640, sand=256, egg=9), gone=("-3,64,-3",), wrote=["Closet", "Stones", "Unsorted", "Unsorted"],
        player=farmhand(("sort the chests", 1)), says="I put up another with the same sign"), None, None),
    "a chest of its own in the closet": (dict(FITTED, orders=2, seconds=110, policy=dict(ALERT, chests=dict(settled=0), closet=dict(high=2, more=[])), doubles=3,
        containers={"43,64,-6": {}, "43,64,-7": {}, "43,64,-9": {}, "43,64,-10": dict(dirt=1280, egg=3, chest=2, oak_sign=1)},
        treasure=dict(dirt=1280, egg=3), chest={"43,64,-10": dict(egg=3)}, wrote=["Closet", "Dirt", "Stones", "Unsorted"],
        player=farmhand(("sort the chests", 1)), says="I put up a chest for"), None, None),
    "no room left in the closet": (dict(FITTED, orders=2, seconds=80, policy=dict(ALERT, chests=dict(settled=0), closet=dict(high=1, more=[])), doubles=2,
        containers={"43,64,-6": {}, "43,64,-7": {}, "43,64,-9": {}, "43,64,-10": dict(dirt=1280, egg=3, chest=2, oak_sign=1)},
        treasure=dict(dirt=1280, egg=3), wrote=["Closet", "Stones", "Unsorted"], player=farmhand(("sort the chests", 1)), says="no room left in the closet"), None, None),
    "plants saplings from the closet": (dict(FITTED, orders=3, seconds=130, policy=ALERT, trees=[[24, 6]], there=["oak_sapling", 24, 6, 1],
        signs=FITTED["signs"] | {"28,64,0": dict(facing="south", text="Tree farm")},
        containers={"-3,64,-3": dict(egg=9), "43,64,-6": {}, "43,64,-7": {}, "43,64,-9": {}, "43,64,-10": dict(oak_sapling=3)},
        player=farmhand(("take stock", 1), ("plant oak", 3))), None, None),
    "follows the owner into the closet": (dict(FITTED, orders=3, seconds=90, containers={"-3,64,-3": {}, "43,64,-6": {}, "43,64,-7": {}, "43,64,-9": {}, "43,64,-10": {}},
        player=dict(FARMER, script=[dict(say="Agent, this is home"), dict(to=[40.5, 64, 1.5], say="Agent, follow me", replies=1), dict(to=[47.5, 64, -9.5], told=["I'm here", 1], say="Agent, follow me")])), None, True),
    "follows the owner out of the closet": (dict(FITTED, orders=4, seconds=110, containers={"-3,64,-3": {}, "43,64,-6": {}, "43,64,-7": {}, "43,64,-9": {}, "43,64,-10": {}},
        player=dict(FARMER, script=[dict(say="Agent, this is home"), dict(to=[40.5, 64, 1.5], say="Agent, follow me", replies=1), dict(to=[47.5, 64, -9.5], told=["I'm here", 1], say="Agent, follow me"),
            dict(to=[36.5, 64, 3.5], told=["I'm here", 2], say="Agent, come here")])), None, True),
    "starving outside the closet": (dict(FITTED, orders=2, seconds=70, food=5, policy=ALERT,
        containers={"2,64,-3": dict(egg=9), "-3,64,-3": dict(cobblestone=9), "0,64,-5": dict(oak_log=3), "3,64,-5": dict(dirt=3), "43,64,-6": {}, "43,64,-7": {}, "43,64,-9": {}, "43,64,-10": dict(bread=20)},
        player=dict(farmhand(("get food", 1)), at=[1.5, 64, .5]), says="I have food now"), None, None),
    "waits until the chests are free": (dict(FITTED, orders=2, seconds=90, chests_busy=8, policy=dict(ALERT, chests=dict(settled=0), closet=dict(high=2, more=[])),
        containers={"-3,64,-3": dict(cobblestone=300), "43,64,-6": {}, "43,64,-7": {}, "43,64,-9": {}, "43,64,-10": {}}, chest={"43,64,-7": dict(cobblestone=300)},
        player=farmhand(("sort the chests", 1)), says="I'll wait until they are done"), None, None),
    "puts one thing in the chest": (dict(orders=2, seconds=40, policy=ALERT, stock=dict(iron_sword=1, torch=5), containers={"-3,64,-3": dict(egg=3)},
        chest={"-3,64,-3": dict(egg=3, iron_sword=1)}, player=farmhand(("deposit iron sword", 1)), says="I put 1 iron sword in the chest"), None, None),
    "minerals, soil and mob drops in the closet": (dict(FITTED, orders=2, seconds=170, policy=dict(ALERT, chests=dict(settled=0), closet=dict(high=3)), doubles=5,
        containers={"43,64,-6": {}, "43,64,-7": {}, "43,64,-9": {}, "43,64,-10": dict(gravel=487, dirt=175, flint=41, redstone=197, coal=130, diamond=54, bone=70, string=65, egg=3, chest=6, oak_sign=3)},
        treasure=dict(gravel=487, dirt=175, flint=41, redstone=197, coal=130, diamond=54, bone=70, string=65, egg=3), chest={"43,64,-10": dict(egg=3)},
        wrote=["Closet", "Minerals", "Mob drops", "Soil", "Stones", "Unsorted"], player=farmhand(("sort the chests", 1)), says="I put up a chest for mob drops"), None, None),
    "goes on with the closet after a restart": (dict(orders=2, seconds=9, then=230, cut=True, later=[dict(say="Agent, set up the closet", replies=1)], doubles=3,
        policy=dict(ALERT, chests=dict(settled=0), closet=dict(high=2, batch=1, order=[["stones"], ["seeds"], ["unsorted"]])), blocks=CLOSET,
        marks=[dict(name="closet", position=[46, 66, -3], sign=True)], signs={"46,66,-3": dict(facing="south", text="Closet")},
        containers={"-3,64,-3": dict(oak_log=60, wheat_seeds=300, cobblestone=900, egg=3)}, treasure=dict(wheat_seeds=300, cobblestone=900, egg=3),
        stock=dict(stone_pickaxe=1), player=farmhand(("set up the closet", 1)), says="Everything at home has moved"), None, None),
    "sets up and fills a large closet": (dict(orders=2, seconds=480, policy=dict(ALERT, chests=dict(settled=0), closet=dict(high=3, batch=4)), blocks=LARGE,
        marks=[dict(name="closet", position=[46, 66, -3], sign=True)], doubles=13, stock=dict(stone_pickaxe=1), player=farmhand(("set up the closet", 1)),
        signs={"46,66,-3": dict(facing="south", text="Closet"), "-7,64,-8": dict(facing="east", text="Cobblestone"), "-7,64,-4": dict(facing="east", text="Wheat seeds")},
        containers={"-3,64,-3": dict(oak_log=130, egg=60, oak_planks=640, iron_ingot=300, poppy=200), "-8,64,-8": dict(cobblestone=1700), "-12,64,-8": dict(cobblestone=1700),
                    "-8,64,-6": dict(cobbled_deepslate=1700), "-12,64,-6": dict(cobblestone=1500, diorite=100), "-8,64,-4": dict(wheat_seeds=1700), "-12,64,-4": dict(wheat_seeds=1700),
                    "-8,64,-2": dict(wheat_seeds=1700), "-12,64,-2": dict(beetroot_seeds=1700), "-8,64,0": dict(beetroot_seeds=900, wheat=600), "-12,64,0": dict(wheat=1700),
                    "-8,64,2": dict(diamond=30, redstone=400, raw_iron=90, stone_pickaxe=6)},
        treasure=dict(cobblestone=4900, wheat_seeds=5100, beetroot_seeds=2600, wheat=2300, diamond=30), says="Everything at home has moved"), None, None),
    "signs for the chests he makes": (dict(orders=2, seconds=140, containers={"-3,64,-3": dict(wheat_seeds=1050, chest=2, spruce_sign=1, egg=3)}, chest={"-3,64,-3": dict(egg=3)}, treasure=dict(wheat_seeds=1050),
        doubles=1, wrote=["Wheat seeds"], stock=dict(stone_pickaxe=1), player=farmhand(("sort the chests", 1))), None, None),
    "leaves new and piled chests alone": (dict(orders=2, seconds=80, containers={"-3,64,-3": dict(egg=3), "6,64,3": {}, "6,64,-3": {}, "6,65,-3": {}}, chest={"-3,64,-3": dict(egg=3), "6,64,3": {}, "6,64,-3": {}, "6,65,-3": {}},
        stock=dict(stone_pickaxe=1), player=farmhand(("pick up the empty chests", 1))), None, None),
    "reaches a high chest after he stood on a step": (dict(orders=2, seconds=90, signs={"7,64,-3": dict(facing="east", text="egg"), "7,65,-3": dict(facing="east", text="egg"), "7,66,-3": dict(facing="east", text="Cobblestone")},
        blocks={f"{x},64,{z}": "dirt" for x in range(-1, 4) for z in range(-5, 0)}, containers={"1,65,-3": dict(cobblestone=300)} | {f"6,{y},-3": {} for y in (64, 65, 66)}, chest={"6,66,-3": dict(cobblestone=300)},
        stock=dict(stone_pickaxe=1), player=farmhand(("sort the chests", 1))), None, None),
    "reaches the fifth chest of a pile": (dict(orders=2, seconds=90, signs={f"7,{y},-3": dict(facing="east", text="egg") for y in (64, 65, 66, 67)} | {"7,68,-3": dict(facing="east", text="Cobblestone")},
        containers={"-3,64,-3": dict(cobblestone=300)} | {f"6,{y},-3": {} for y in range(64, 69)}, chest={"6,68,-3": dict(cobblestone=300)}, stock=dict(stone_pickaxe=1), player=farmhand(("sort the chests", 1))), None, None),
    "sorts one thing": (dict(orders=2, seconds=80, containers={"-3,64,-3": dict(cobblestone=100, dirt=70, egg=3), "6,64,-3": dict(cobblestone=30), "6,64,3": {}, "6,64,4": {}}, halves={"6,64,4": "6,64,3"},
        chest={"-3,64,-3": dict(dirt=70, egg=3), "6,64,-3": {}}, treasure=dict(cobblestone=130), stock=dict(stone_pickaxe=1), player=farmhand(("sort cobblestone", 1))), None, None),
    "uses an empty chest before he makes one": (dict(orders=2, seconds=80, containers={"-3,64,-3": dict(oak_log=16, oak_sign=1, wheat_seeds=1050, egg=3), "6,64,3": {}, "6,64,4": {}}, halves={"6,64,4": "6,64,3"}, doubles=1,
        chest={"-3,64,-3": dict(oak_log=16, egg=3)}, treasure=dict(wheat_seeds=1050), stock=dict(stone_pickaxe=1), player=farmhand(("sort the chests", 1))), None, None),
    # He has just seen two chests in there. While he looks into the other one, the owner takes them.
    "makes the chests that somebody has taken": (dict(orders=3, seconds=110, blocks={"-3,64,3": "crafting_table"}, doubles=1, containers={"-3,64,-3": dict(chest=2, wheat_seeds=1050), "6,64,-3": dict(oak_log=16)},
        wrote=["Wheat seeds"], chest={"-3,64,-3": dict(oak_sign=2), "6,64,-3": dict(oak_log=10)}, treasure=dict(wheat_seeds=1050), stock=dict(stone_pickaxe=1), player=dict(FARMER, script=[dict(say="Agent, this is home"),
        dict(say="Agent, sort the chests", replies=1), dict(taken={"-3,64,-3": dict(chest=2)}, after=4.6)])), None, None),
    "opens no more blocks than he lacks": (dict(orders=2, seconds=60, holds="torch", containers={"-3,64,-3": dict(coal=3, coal_block=2, stick=9)},
        player=farmhand(("make 16 torches", 1))), None, None),
    "opens a block when loose ones run out": (dict(orders=2, seconds=60, holds="torch", containers={"-3,64,-3": dict(coal_block=2, stick=9)}, chest={"-3,64,-3": dict(coal_block=1, stick=7)},
        player=farmhand(("make eight torches", 1))), None, None),
    "leaves out a chest that is full": (dict(orders=2, policy=ALERT, containers={"-3,64,-3": dict(oak_log=16, coal=8, cobblestone=1600), "6,64,-3": dict(egg=2)},
        chest={"-3,64,-3": dict(oak_log=16, coal=8, cobblestone=1600), "6,64,-3": dict(dirt=12, egg=5)}, stock=dict(stone_pickaxe=1, iron_sword=1, dirt=28, egg=3), player=farmhand()), None, None),
    "puts things away by himself": (dict(orders=2, policy=ALERT, containers={"-3,64,-3": dict(oak_log=16, coal=8)}, chest={"-3,64,-3": dict(oak_log=16, coal=8, dirt=12, egg=3)},
        stock=dict(stone_pickaxe=1, iron_sword=1, dirt=28, egg=3), player=farmhand()), ["settled", "Hermione counting", "Caesar idea_tidy", "returned"], None),
    "fetches wood by himself": (dict(MEADOW, orders=2, seconds=80, policy=ALERT, containers={"-3,64,-3": dict(oak_log=13, coal=8)}, stock=dict(stone_pickaxe=1, iron_sword=1),
        chest={"-3,64,-3": dict(oak_log=16, coal=8)}, player=farmhand()), ["settled", "Hermione counting", "Caesar idea_stock", "getting", "delivered"], None),
    "an order goes before his own work": (dict(orders=4, seconds=80, policy=ALERT, containers={"-3,64,-3": dict(oak_log=16, coal=8)}, stock=dict(stone_pickaxe=1, iron_sword=1),
        blocks=plot(lambda x, z: "wheat:7"), player=dict(FARMER, script=[dict(say="Agent, this is home"), dict(say="Agent, where are you", replies=1),
        dict(say="Agent, go home", replies=5, wait=100)])), ["settled", "whereabouts", "Hermione counting", "Caesar idea_farm", "farming", "homeward", "homecoming"], None),
    "makes himself useful when asked": (dict(orders=4, containers={"-3,64,-3": dict(oak_log=16, coal=8)}, stock=dict(stone_pickaxe=1, iron_sword=1, dirt=30),
        player=farmhand(("any ideas", 1), ("make yourself useful", 2))),
        ["settled", "Caesar could", "self_starting", "Hermione counting", "Caesar idea_tidy", "returned"], None),
    "waits when told to": (dict(orders=3, policy=ALERT, containers={"-3,64,-3": dict(oak_log=16, coal=8)}, stock=dict(stone_pickaxe=1, iron_sword=1, dirt=30),
        player=farmhand(("take a break", 1), ("where are you", 2))), ["settled", "waiting", "whereabouts"], None),
    "over a field": (dict(blocks={f"{x},{y},{z}": name for x in range(4, 26) for z in range(-45, 46) for y, name in ((63, "farmland"), (64, "wheat"))},
        player=dict(at=[30.5, 64, .5], script=[dict(say="Agent, come here")])), ["coming", "arrived"], True),
    "the owner stands in a field": (dict(blocks={f"{x},{y},{z}": name for x in range(8, 21) for z in range(-6, 7) for y, name in ((63, "farmland"), (64, "wheat"))},
        player=dict(at=[14.5, 63.9375, .5], script=[dict(say="Agent, come here")])), ["coming", "arrived"], True),
    # Signed in on top of a tree that stands in the water, eight blocks up. Water breaks the fall.
    "down from a tree in the sea": (dict(start=[40.5, 72, .5], sea=[[0, 30, -22, 18]], policy=ISLAND, unhurt=True, blocks=TREETOP, player=dict(at=[20.5, 64, .5], script=[COME])), None, True),
    # Water at the foot of the tree, but walls around it: down there he would be caught.
    "no jump into a gully": (dict(start=[40.5, 72, .5], sea=[[0, 30, -22, 18]], policy=ISLAND, unhurt=True, seconds=40, blocks=TREETOP | {f"{x},{y},{z}": "stone" for x in range(36, 46) for z in range(-4, 6)
        for y in range(60, 68) if x in (36, 45) or z in (-4, 5)}, player=dict(at=[20.5, 64, .5], script=[COME])), "treed", None),
    "walled in, with the sea around": (dict(sea=[[-26, 60, -22, 18]], policy=ISLAND, blocks={f"{x},{y},{z}": "stone" for x in range(10, 15)
        for z in range(-2, 3) for y in (64, 65, 66) if x in (10, 14) or z in (-2, 2)}, player=dict(at=[12.5, 64, .5], script=[dict(say="Agent, come here")])),
        ["blocked"], None),
    "the owner is across the water": (dict(sea=[[-26, 30, -22, 18], [44, 70, -22, 18]], policy=ISLAND, seconds=60, player=dict(at=[45.9, 64, .5],
        script=[dict(say="Agent, come here")])), ["swimming", "arrived"], True),
    "the owner is in the water": (dict(sea=[[-26, 30, -22, 18]], policy=ISLAND, seconds=60, player=dict(at=[42.5, 62.6, .5],
        script=[dict(say="Agent, come here")])), ["swimming", "arrived"], None),
    "back to land after a swim to the owner": (dict(sea=[[-26, 30, -22, 18]], policy=ISLAND, orders=2, seconds=80, player=dict(at=[42.5, 62.6, .5],
        script=[dict(say="Agent, come here"), dict(to=[20.5, 64, .5], say="Agent, come here", replies=2)])),
        ["swimming", "arrived", "ashore", "coming", "arrived"], True),
    "up a step under low leaves": (dict(terraces=[dict(axis="x", **{"from": 6}, rise=1)], blocks={f"{x},{y},{z}": "oak_leaves" for x in (4, 5, 6) for y in (66, 67)
        for z in range(-40, 41)}, player=dict(at=[12.5, 65, .5], script=[dict(say="Agent, come here")])), ["coming", "learned_leaves", "arrived"], True),
    "straight to the sea": (dict(sea=[[-150, 30, -90, 90], [54, 80, -10, 14]], policy=dict(chart=dict(out=64, view=3)), seconds=100, player=dict(at=[2.5, 64, .5],
        script=[dict(say="Agent, this is home"), dict(say="Agent, explore the sea", replies=1)]), orders=2), ["settled", "Columbus sighted_land", "landfall", "returning", "swum"], None),
    "stop out on the water": (dict(sea=[[-26, 30, -22, 18]], policy=ISLAND, seconds=100, player=dict(at=[2.5, 64, .5],
        script=[dict(say="Agent, explore"), dict(say="Agent, stop", after=52)])), ["Caesar charted", "sailing*", "ashore", "stopped"], None),
    "signed in on the water": (dict(sea=[[-26, 30, -22, 18]], policy=ISLAND, start=[70.5, 63, .5], seconds=100, player=dict(at=[72.5, 64, .5],
        script=[dict(say="Agent, explore"), dict(say="Agent, stop", replies=2)])), ["ashore", "Caesar charted", "sailing*", "stopped"], None),
    "too late to swim out": (dict(sea=[[-26, 30, -22, 18]], policy=ISLAND, time=9000, player=dict(at=[2.5, 64, .5],
        script=[dict(say="Agent, explore")])), ["Caesar charted", "sailing*", "stuck"], None),
    "charting goes on after a restart": (dict(sea=[[-150, 150, -90, 90]], policy=dict(chart=dict(view=3), expedition=dict(actions=60)), seconds=100,
        player=dict(at=[2.5, 64, .5], script=[dict(say="Agent, explore")]), later=[dict(say="Agent, explore")]), "charting_on", None),
    "no iron anywhere": (dict(MEADOW, policy=NEARBY, seconds=100, stock=dict(stone_pickaxe=1), player=dict(at=[2.5, 64, 2.5], script=[
        dict(say="Agent, make an iron sword")])), ["Caesar needs", "searching*", "nowhere"], None),
    "where are you": (dict(player=dict(at=[2.5, 64, 2.5], script=[dict(say="Agent, where are you?")])), ["whereabouts"], None),
    "the planner hands an order out again": (dict(orders=2, policy=dict(EAGER, expedition=dict(NEARBY["expedition"], step=40, actions=45)),
        player=dict(at=[2.5, 64, .5], script=[dict(say="Agent, get wool")])),
        ["getting", "searching*", "weary", "Caesar reassigned", "getting", "searching*", "weary", "Caesar aside"], None),
    "stop pauses and continue resumes": (dict(orders=2, policy=EAGER, blocks=pool(range(14, 20), range(-3, 4), "sand"), player=dict(
        at=[2.5, 64, .5], script=[dict(say="Agent, get three sand"), dict(say="Agent, stop", after=5), dict(say="Agent, continue", replies=2, wait=150)])),
        ["getting", "stopped", "Caesar reassigned", "getting", "holding"], None),
    "called away and back to work": (dict(MEADOW, orders=2, policy=EAGER, player=dict(at=[10.5, 64, 10.5], script=[
        dict(say="Agent, make a stone pickaxe"), dict(say="Agent, come here", replies=1, wait=120)])),
        ["Caesar needs", "coming", "arrived", "Caesar reassigned", "Caesar needs", "made"], None),
    "forget it": (dict(orders=2, blocks=pool(range(14, 20), range(-3, 4), "sand"), player=dict(at=[2.5, 64, .5], script=[
        dict(say="Agent, get three sand"), dict(say="Agent, forget it", after=5), dict(say="Caesar, what are you working on?", replies=3)])),
        ["getting", "forgotten", "stopped", "Caesar nothing"], None),
    "where is the sand": (dict(orders=2, blocks=pool(range(5, 9), range(-3, 4), "sand"), player=dict(at=[2.5, 64, .5], script=[
        dict(say="Agent, get sand"), dict(say="Hermione, where is sand?", replies=2)])), ["getting", "holding", "Hermione spotted"], None),
    "full of food": (dict(stock=dict(bread=5), player=dict(at=[2.5, 64, .5], script=[dict(say="Agent, get food")])), ["stocked"], None),
    "night falls on the way": (dict(player=dict(at=[25.5, 64, .5], script=[COME, dict(after=6, night=True)])),
                               ["coming", "dark"], False),
}


def random_world(seed):
    """Rolling steps, ponds, grass and pillars between Adam and the player."""
    r = random.Random(seed)
    x, z = r.randint(12, 24), r.randint(-14, 14)
    slopes = [dict(axis="x", rise=r.choice((1, 1, -1)), **{"from": n}) for n in sorted(r.sample(range(2, 11), r.randint(0, 4)))]
    height = lambda a: 63 + sum(s["rise"] for s in slopes if a >= s["from"])
    blocks = {}
    for _ in range(r.randint(0, 3)):
        a, b, size = r.randint(3, x-4), r.randint(-12, 12), r.randint(1, 3)
        for i in range(a, a+size):
            for j in range(b, b+2*size):
                blocks[f"{i},{height(i)},{j}"] = "water"
    for _ in range(r.randint(0, 14)):
        a, b = r.randint(3, x-4), r.randint(-14, 14)
        blocks.update({f"{a},{height(a)+h},{b}": "stone" for h in (1, 2, 3)})
    return dict(grass=r.choice([0, 0, 5, 3]), terraces=slopes, blocks=blocks,
                player=dict(at=[x+r.random(), height(x)+1, z+r.random()], script=[COME])), ["coming", "arrived"], True


def hunted_world(seed):
    """A random world with up to two mobs. He must survive, whatever he manages to do."""
    spec, _, _ = random_world(seed)
    r = random.Random(-seed-1)
    floor = lambda x: 64 + sum(s["rise"] for s in spec["terraces"] if x >= s["from"])
    spec["mobs"] = []
    for _ in range(r.randint(1, 2)):
        x, z = r.randint(-12, 16), r.choice((-1, 1))*r.randint(4, 12)
        name = r.choice(("zombie", "zombie", "creeper"))
        spec["mobs"].append(dict(name=name, at=[x+.5, floor(x), z+.5], speed=.1 if name == "creeper" else .115))
    spec["stock"] = dict(stone_pickaxe=1) if r.random() < .5 else {}
    return spec, None, None


def armed_world(seed):
    """The same world and mobs, but he carries a sword."""
    spec, _, _ = hunted_world(seed)
    return dict(spec, stock=dict(stone_sword=1)), None, None


def night_world(seed):
    """Dig in on random ground, climb out, and walk to the player."""
    spec, _, _ = random_world(seed)
    spec.update(time=12500)
    spec["player"]["script"] = [dict(replies=2, wait=20, time=1000), dict(COME, replies=2, wait=2500)]
    return spec, None, True


def expected(reply, known):
    """A reply key, or who says it and the key. Every search is announced by one of the explorers, at least once."""
    if reply == "searching*":
        return SEARCHING
    if reply == "sailing*":
        return SAILING
    if reply == "fighting*":
        return FIGHTING
    by, _, key = reply.rpartition(" ")
    return (by and by+": ") + known[key]


def hunt_world(seed):
    """Make a bed on random ground, with sheep of several colours around and some mobs."""
    spec, _, _ = random_world(seed)
    r = random.Random(7*seed+1)
    floor = lambda x: 64 + sum(t["rise"] for t in spec["terraces"] if x >= t["from"])
    spots = [(r.randint(-24, 24), r.choice((-1, 1))*r.randint(8, 24)) for _ in range(r.randint(5, 8))]
    spec["animals"] = [dict(at=[x+.5, floor(x), z+.5], color=r.choice((0, 0, 15))) for x, z in spots]
    spec["stock"] = dict(oak_log=2) | (dict(stone_pickaxe=1) if r.random() < .5 else {})
    spec["player"]["script"] = [dict(say="Agent, make a bed")]
    spec.update(seed=seed+1, policy=NEARBY)
    return spec, None, None


def matches(said, replies):
    """Placeholders in a reply may stand for anything."""
    if SAILING in replies:  # Out, and back again, in every direction.
        trip = re.compile(r"(Magellan|Columbus|Cortes|Buzz): The land here is charted\..+|No land out here\..+")
        said = [SAILING if trip.fullmatch(line) else line for line in said or ()]
        said = [line for i, line in enumerate(said) if line != SAILING or said[i-1:i] != [SAILING]]
    if SEARCHING in replies:
        guide = re.compile(r"(Magellan|Columbus|Cortes|Buzz): Looking for .+")
        said = [SEARCHING if guide.fullmatch(line) else line for line in said or ()]
        said = [line for i, line in enumerate(said) if line != SEARCHING or said[i-1:i] != [SEARCHING]]
    if FIGHTING in replies:  # A fight that is interrupted and taken up again is announced again.
        fight = re.compile(r"There's an? .+! I'm fighting it\.")
        said = [FIGHTING if fight.fullmatch(line) else line for line in said or ()]
        said = [line for i, line in enumerate(said) if line != FIGHTING or said[i-1:i] != [FIGHTING]]
    return len(said or ()) == len(replies) and all(
        re.fullmatch(re.sub(r"\\\{\w+\\\}", ".+", re.escape(r)), s) for s, r in zip(said, replies))


@contextlib.contextmanager
def adviser():
    """A model server that always wants the last job on the list. Gives the settings for it."""
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            asked = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            choice = asked["format"]["properties"]["choice"]["enum"][-1]
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps(dict(message=dict(content=json.dumps(dict(reason="A test.", choice=choice))))).encode())

        def log_message(self, *_):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield dict(provider="ollama", url=f"http://127.0.0.1:{server.server_port}", model="simulated")
    finally:
        server.shutdown()
        server.server_close()


def run(name):
    spec, replies, beside = (random_world(name) if isinstance(name, int) else
                             hunted_world(int(name[4:])) if name.startswith("mob ") else
                             armed_world(int(name[6:])) if name.startswith("armed ") else
                             hunt_world(int(name[5:])) if name.startswith("hunt ") and name[5:].isdigit() else
                             night_world(int(name[6:])) if name.startswith("night ") and name[6:].isdigit() else SCENARIOS[name])
    spec = json.loads(json.dumps(dict(dict(start=START), **spec)))
    spec["player"]["name"] = "owner"
    with tempfile.TemporaryDirectory() as home:
        cache = Path(home) / "cache"
        cache.mkdir()
        (cache / "world.json").write_text(json.dumps(spec))
        config = Configuration(host="127.0.0.1", port=25565, version=DEFAULT.version, world="simulation",
                               username="fixture", auth_ui="terminal")
        config.knowledge = replace(DEFAULT, policy=merge(merge(DEFAULT.policy, spec.get("policy", {})), dict(goals=dict(order=spec.get("aims", [])))))
        config._binding, config._trial, config._commander = dict(config), True, "owner"

        if "settings" in spec:
            polls = iter([None, None, spec["settings"]])

            def poll():
                """The files change shortly after he is there, or once he has said something."""
                if spec.get("after", "") not in text.getvalue():
                    return None
                change = next(polls, None)
                if change is False:
                    raise ValueError("Expected a comma")
                return change and replace(config.knowledge, policy=merge(config.knowledge.policy, change))
            config.watch = SimpleNamespace(poll=poll)

        async def ready(*_):
            return SimpleNamespace(version=DEFAULT.version, protocol=DEFAULT.protocol, latency_ms=0)

        async def occupy():
            """Another agent goes into the mining room as soon as it is ready."""
            while "room in the mine is ready" not in text.getvalue() or not others.take("mine-room"):
                await asyncio.sleep(.02)
            looks = len(others.looked)
            await asyncio.sleep(spec["occupied"])
            others.waited = len(others.looked)-looks
            others.free("mine-room")

        async def busy():
            """Another agent is at the chests from the start, until a while after he has said that he waits."""
            others.take("chests")
            while "wait until they are done" not in text.getvalue():
                await asyncio.sleep(.02)
            await asyncio.sleep(spec["chests_busy"])
            others.free("chests")

        async def limited():
            if spec.get("marks"):  # Seen on an earlier day.
                sites.keep(config, "marks", spec["marks"])
            if spec.get("closet"):
                sites.keep(config, "closet", spec["closet"])
                sites.keep(config, "signs", [dict(blocks=e["blocks"], kind="unsorted") if e["words"] == ["unsorted"] else dict(blocks=e["blocks"], kind="item", of=e["words"]) for e in spec["closet"]])
                then = (datetime.now(timezone.utc)-timedelta(hours=1)).isoformat()
                scope = dict(host=config["host"], port=config["port"], version=config["version"], world=config["world"], dimension="overworld", position=[44, 64, -7])
                with (state.folder() / "sessions.jsonl").open("a") as log:
                    for e in spec["closet"]:
                        held = next((spec["containers"][at] for p in e["blocks"] if spec["containers"].get(at := ",".join(map(str, p)))), {})
                        log.write(json.dumps(dict(timestamp=then, action="look", passed=True, observation=dict(scope=scope), containers=e["blocks"],
                                                  contents=dict(blocks=e["blocks"], items=held, free=54-sum(-(-n//64) for n in held.values())))) + "\n")
            guest = asyncio.create_task(occupy()) if spec.get("occupied") else asyncio.create_task(busy()) if spec.get("chests_busy") else None
            try:
                async with asyncio.timeout(spec.get("seconds", 50)):
                    config.returning = spec.get("returning", False)
                    return await live.live_session(config, cache, orders=spec.get("orders", 1))
            except TimeoutError:
                return "timed out"
            finally:
                if guest:
                    guest.cancel()

        text = io.StringIO()
        others = state.Claims(Path(home) / ".local/state/ai_agents/claims" / state.key(sites.scope(config)))
        others.looked, others.waited, taken = [], 0, state.Claims.taken

        def watched(claims, what):
            """Note how often he found the room occupied."""
            found = taken(claims, what)
            if found and what == "mine-room":
                others.looked.append(what)
            return found

        if spec.get("taught"):  # What another agent of this world has found out.
            state.write(Path(home) / ".local/state/ai_agents/lessons" / (state.key(sites.scope(config)) + ".json"), json.dumps(dict(lessons=spec["taught"])))
        for what in spec.get("theirs", ()):
            others.take(what)
        with patch.dict(os.environ, HOME=home), patch.object(state.Claims, "taken", watched), patch.object(player, "ensure_ready", ready), \
                patch.object(player, "BRIDGE", player.BRIDGE.with_name("world-sim.cjs")), \
                contextlib.redirect_stdout(text), adviser() if spec.get("advised") else contextlib.nullcontext() as config.inference:
            code = asyncio.run(limited())
            if later := spec.get("later"):  # Sign out, and go on in a new session with the same files.
                left_off = json.loads((cache / "world.json").read_text())
                left_off["player"]["script"] = later
                if strayed := spec.get("strayed"):  # He was cut short while digging: he stands where his map does not reach.
                    left_off["start"] = strayed["at"]
                    left_off["blocks"] |= strayed["blocks"]
                (cache / "world.json").write_text(json.dumps(left_off))
                spec["orders"] = 1
                spec["seconds"] = spec.get("then", spec.get("seconds", 50))
                code = (None if spec.get("cut") else code) or asyncio.run(limited())
        end = json.loads((cache / "world.json").read_text())
        noted = Path(home) / ".local" / "state" / "ai_agents" / "advice.jsonl"
        advised = [json.loads(line) for line in noted.read_text().splitlines()] if noted.exists() else []
    (x, y, z), (a, b, c) = end["start"], end["player"]["at"]
    moves = [s["to"] for s in end["player"].get("script", ()) if "to" in s]
    a, b, c = moves[-1] if moves else (a, b, c)
    known = DEFAULT.policy["requests"]["replies"]
    arrived = hypot(a-x, c-z) <= 2 and abs(b-y) <= 1.5
    left = "leaving" in (replies or ()) or name == "killed by surprise" or str(name).startswith(("mob ", "armed "))
    # Every line of a scout begins with a call. It is left out below, and a line without it is wrong.
    calls = {n: resolve(DEFAULT.version, agent=n.lower()).policy["requests"]["hail"] for n in ("Magellan", "Columbus", "Cortes", "Buzz", "Bell", "Baret", "Coleman", "Ride")}
    said, scout = [], None
    for line in end.get("said") or []:
        speaker, _, rest = line.partition(": ")
        if speaker in calls and rest != "" and not rest.startswith(calls[speaker]) and speaker != scout:
            line = f"{speaker} forgot to call: {rest}"
        elif speaker in calls:
            line = f"{speaker}: {rest.removeprefix(calls[speaker]+' ')}"
        scout = speaker if speaker in calls else None  # A long message takes several lines, and only the first has the call.
        said.append(line)
    # After every reply about trouble he must add where he is. That line is left out of the comparison.
    place = re.compile(r"I'm at -?\d+ -?\d+ -?\d+\.")
    troubles = [i for i, line in enumerate(said) if any(matches([line], [known[r]]) for r in DEFAULT.policy["requests"]["located"])]
    placed = all(place.fullmatch((said+[""])[i+1]) for i in troubles)
    told = [line for i, line in enumerate(said) if not (place.fullmatch(line) and i-1 in troubles)]
    if name not in SCENARIOS:  # What he learns on random ground depends on the ground.
        told = [line for line in told if not any(matches([line], [text]) for key, text in known.items() if key.startswith("learned_"))]
    if replies == "treed":  # He stays up there.
        talk, replies = y == 72, None
    elif replies == "eve":
        talk, replies = any(matches([line], [known["idea_explore"]]) for line in (l.removeprefix("Caesar: ") for l in told)) and "Hermione: "+known["counting"] in told, None
    elif replies in ("settings", "settings_bad"):
        talk = placed and told.count("I have new settings and go by them now.") == (replies == "settings") and told[-1] == ("Present." if replies == "settings" else known["arrived"])
        talk, replies = talk and any("Expected a comma" in line for line in told) == (replies == "settings_bad"), None
    elif replies == "again":
        order = [next((i for i, line in enumerate(told) if part in line), 999) for part in ("charted everything", "I have new settings", "You may go up to 96 blocks")]
        talk, replies = order == sorted(order) and order[-1] < 999, None
    elif replies in ("wider", "close"):
        talk, replies = placed and any("You may go up to 96 blocks from home now" in line for line in told) == (replies == "wider"), None
    elif replies == "back_home":  # However his trip ended, he is at home again.
        talk, replies = placed and math.hypot(x, z) <= 12, None
    elif replies == "charting_on":  # Twice, and with every direction left to one of the explorers.
        talk, replies = placed and told.count(known["charting_on"]) == 2 and any(" I'm charting the " in line for line in told), None
    elif replies == "landfall":  # Over the water, a look around, and home again.
        shore = [any(known[r] in line for line in told) for r in ("landfall", "returning", "beyond")]
        talk, replies = placed and all(shore) and -27 <= x <= 31 and y >= 64, None
    else:
        talk = placed and (replies is None or matches(told, [expected(r, known) for r in replies or ()]))
    talk = talk and all(end["containers"][at] == held for at, held in spec.get("chest", {}).items())
    talk = talk and not {*(end.get("containers") or {}), *(end.get("halves") or {})} & set(spec.get("gone", ()))
    talk = talk and spec.get("wrote") in (None, sorted(sign["text"] for sign in (end.get("signs") or {}).values()))
    # What has to stay in the mine.
    talk = talk and all(any(held.get(item) for at, held in end["containers"].items() if int(at.split(",")[1]) <= 60) for item in spec.get("deeper", ()))
    talk = talk and end.get("furnace") == spec.get("furnace")
    talk = talk and ("doubles" not in spec or len(end.get("halves") or {}) == spec["doubles"])
    talk = talk and spec.get("holds", "white_bed") in {**end["stock"], **({} if "holds" in spec else {"white_bed": 1})}
    talk = talk and spec.get("brews") in (None, *(item for held in (end.get("containers") or {}).values() for item in held))
    # So many worn pickaxes had to be used up. None may have been made, and one new one must still be in the chest.
    if spec.get("wears"):
        talk = talk and sum("stone pickaxe" in line and "out of the chest" in line for line in said) == 1 and not any("I have the" in line and "pickaxe" in line for line in said)
        talk = talk and 1 <= sum(held.get("stone_pickaxe", 0) for held in end["containers"].values()) <= 8-spec["wears"]
    # The model was asked. The replies show that it changed nothing.
    if spec.get("advised"):
        talk = talk and any("choice" in row for row in advised)
    talk = talk and not any(words in line for words in spec.get("shuns", ()) for line in told)
    talk = talk and (not spec.get("occupied") or others.waited >= 2)
    if spec.get("unhurt"):
        talk = talk and end.get("fell", 0) == 0
    # Nothing dug and nothing left standing: every block is as before, and he has his dirt again unless he had to run.
    if spec.get("untouched"):
        natural = {at: block for at, block in end["blocks"].items() if block != ("air" if int(at.split(",")[1]) > 63 else "grass_block")}
        talk = talk and not natural and (spec["untouched"] == "blocks" or end["stock"].get("dirt", 0) == spec["stock"]["dirt"])
    # So much coal must lie in the chests at home, not in the mine.
    talk = talk and sum(held.get("coal", 0) for at, held in (end.get("containers") or {}).items() if int(at.split(",")[1]) > 60) >= spec.get("hoard", 0)
    # The same for what the mining room has no use for.
    talk = talk and all(sum(held.get(item, 0) for at, held in end["containers"].items() if int(at.split(",")[1]) > 60) >= n for item, n in spec.get("treasure", {}).items())
    # Ore he took out of a floor, with something else in its place.
    talk = talk and all(end["blocks"].get(at, "air") in DEFAULT.mechanics["blocks"]["rubble"] for at in spec.get("whole", ()))
    talk = talk and spec.get("sprouted") in (None, sum(block == "pumpkin_stem:0" for block in end["blocks"].values()))
    talk = talk and spec.get("regrown") in (None, sum(block == "wheat:0" for block in end["blocks"].values()))
    talk = talk and spec.get("wheat") in (None, sum(block == "wheat:0" for block in end["blocks"].values()))
    talk = talk and not (spec.get("clean") and end.get("items"))
    talk = talk and end.get("logins", 1) <= spec.get("most_logins", 99)  # He may not sign out and in again over this.
    talk = talk and not any(spec["unsaid"] in line for line in end.get("said") or ()) if "unsaid" in spec else talk
    talk = talk and (end.get("trips", 0) == spec["visits"] and not end.get("away")) if "visits" in spec else talk
    talk = talk and bool(end.get("portal")) == spec["opened"] if "opened" in spec else talk
    talk = talk and any(spec["says"] in line for line in end.get("said") or ()) if "says" in spec else talk
    if "there" in spec:
        kind, a, b, far = spec["there"]
        talk = talk and any(block == kind and math.hypot(int(at.split(",")[0])-a, int(at.split(",")[2])-b) <= far for at, block in end["blocks"].items())
    talk = talk and spec.get("planted") in (None, *end["blocks"].values())
    if str(name).startswith("hunt "):
        # A colour may be out of reach, but he must say how it ended.
        talk = any(item.endswith("_bed") for item in end["stock"])
        wool = sum(n for item, n in end["stock"].items() if item.endswith("_wool")) + 3*talk
        text.write(f"\nHunted {len(end.get('hunted', ()))}, wool won {wool}, sheep left {len(end['animals'])}, on the ground {end['items']}\n")
    good = (code == 0 or left) and talk and not end.get("died") and not end.get("woken") and not end.get("knocked") and not end.get("ghosts") and beside in (None, arrived) and "porkchop" not in end.get("eaten", [])
    return name, good, end.get("said"), [round(n, 1) for n in end["start"]], text.getvalue()


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--random", type=int, default=0, metavar="N")
    parser.add_argument("--mobs", type=int, default=0, metavar="N")
    parser.add_argument("--armed", type=int, default=0, metavar="N")
    parser.add_argument("--nights", type=int, default=0, metavar="N")
    parser.add_argument("--hunts", type=int, default=0, metavar="N")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--verbose", action="store_true")
    parser.add_argument("only", nargs="?", default="")
    args = parser.parse_args()
    names = [n for n in SCENARIOS if args.only in n] + list(range(args.seed, args.seed+args.random))
    names += [f"mob {n}" for n in range(args.seed, args.seed+args.mobs)]
    names += [f"armed {n}" for n in range(args.seed, args.seed+args.armed)]
    names += [f"night {n}" for n in range(args.seed, args.seed+args.nights)]
    names += [f"hunt {n}" for n in range(args.seed, args.seed+args.hunts)]
    failed = tired = 0
    with ProcessPoolExecutor(max_workers=min(10, os.cpu_count() or 1)) as workers:
        for name, good, said, end, text in workers.map(run, names):
            # A herd can outrun him until his actions are used up. Rarely, and only if he says so.
            weary = str(name).startswith("hunt ") and not good and "Ask me again" in " ".join((said or [])[-2:])
            tired += weary
            failed += not good and not weary
            print("PASS" if good else "FAIL", name, said, end, flush=True)
            if args.verbose or not good:
                print("    " + text.replace("\n", "\n    "), flush=True)
    if tired:
        print(f"{tired} of {args.hunts} hunts ended without a bed because his actions were used up")
    sys.exit(bool(failed) or tired > max(1, args.hunts//10))


if __name__ == "__main__":
    main()
