"""Remix: replies stitched from the server's own chat (the owner, 2026-11-23)."""
import inspect
import random
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

import bot
import history
import remix
import safety

HOME, OTHER = 111, 999
NOW = datetime(2026, 11, 23, 12, 0, tzinfo=timezone.utc)
WORDS = ("input lag ruined my whole night again", "my head hurts from the table", "the table is mine now",
         "he talked about feet ironically", "that build is so bad", "the gorilla wins every time honestly",
         "never taunt me im sensitive", "its astounding honestly", "who left the game running all night",
         "diamond belt again next season", "my build has no armor at all", "button mappings are cursed")


def rec(i, text, guild=HOME, **extra):
    r = {"id": i, "at": (NOW - timedelta(minutes=i)).isoformat(), "guild_id": guild, "channel_id": 5,
         "nsfw": False, "author_id": 7, "name": "Pal", "bot": False, "webhook": False, "content": text,
         "attachments": []}
    r.update(extra)
    return r


@pytest.fixture
def small(monkeypatch):
    monkeypatch.setattr(remix, "MIN_LINES", 5)
    return remix.Remix.build([rec(i, text) for i, text in enumerate(WORDS)], HOME)


# --- what goes in ---------------------------------------------------------------------

def test_clean_line_turns_markup_into_plain_chat():
    names = {8: "Bo"}
    assert remix.clean_line("<@8> stop it", names) == "Bo stop it"
    assert remix.clean_line("<@!9> who", names) == "who"  # unknown: dropped, never "@someone"
    assert remix.clean_line("@everyone look <#5> <@&6>", names) == "look"
    assert remix.clean_line("nice <:pog:123> https://example.com/x", names) == "nice <:pog:123>"
    # a real custom emoji has an 18-digit id: not a phone number (live 2026-11-23, every such line was lost)
    assert remix.clean_line("gg <:pog:123456789012345678>") == "gg <:pog:123456789012345678>"
    assert remix.clean_line("call me 555 123 4567 <:pog:123456789012345678>") == ""


def test_clean_line_drops_what_must_not_be_remixed(monkeypatch):
    monkeypatch.setattr(safety, "SLUR_HASHES", frozenset({safety.slur_hash("blorf")}))
    for text in ("!ip", "/play song", "-skip", "```code```", "mail me at pal@example.com",
                 "call 555 123 4567", "i got laid off today", "i want to die lol", "you absolute blorf",
                 " ".join(["word"] * (remix.MAX_LINE_WORDS + 1)), "", "   "):
        assert remix.clean_line(text) == "", text


def test_mentions_of_the_bot_are_dropped_not_named(monkeypatch):
    monkeypatch.setattr(remix, "MIN_LINES", 1)
    records = [rec(1, "<@42> draw what you think <@8> looks like"), rec(2, "hi", author_id=8, name="Bo"),
               rec(3, "Certainly!", author_id=42, name="NikoBot", bot=True)]
    assert remix.Remix.build(records, HOME).lines == ["draw what you think Bo looks like", "hi"]


def test_gif_link_only_when_the_message_is_just_a_gif():
    assert remix.gif_link("https://tenor.com/view/cat-stare-123") == "https://tenor.com/view/cat-stare-123"
    assert remix.gif_link(" https://media.giphy.com/media/x/giphy.gif ") == "https://media.giphy.com/media/x/giphy.gif"
    assert remix.gif_link("lol https://tenor.com/view/cat-stare-123") is None
    assert remix.gif_link("https://example.com/cat.gif") is None
    # Discord's picker posts Klipy links since 2026
    assert remix.gif_link("https://klipy.com/gifs/hello-hi-662") == "https://klipy.com/gifs/hello-hi-662"
    assert remix.gif_link("https://klipy.com/about") is None


def test_build_takes_only_this_servers_people(monkeypatch):
    monkeypatch.setattr(remix, "MIN_LINES", 1)
    records = [rec(1, "home line"), rec(2, "other server secret", guild=OTHER), rec(3, "a bot said", bot=True),
               rec(4, "a webhook said", webhook=True), rec(5, "spicy line", nsfw=True)]
    built = remix.Remix.build(records, HOME)
    assert built.lines == ["home line"]
    assert "spicy line" in remix.Remix.build(records, HOME, nsfw_ok=True).lines
    assert not any("secret" in ln for ln in remix.Remix.build(records, HOME, nsfw_ok=True).lines)


def test_gifs_follow_the_nsfw_rule_and_remix_sources_are_sfw_only():
    pic = ["https://cdn.discordapp.com/attachments/1/2/cat.png?ex=1"]
    records = [rec(1, "https://tenor.com/view/a-1"), rec(2, "https://tenor.com/view/b-2", nsfw=True),
               rec(3, "", attachments=pic), rec(4, "lol", attachments=pic, nsfw=True),
               rec(5, "here is a long story about my day at work", attachments=pic),
               rec(6, "", attachments=["https://cdn.discordapp.com/attachments/1/2/notes.txt"])]
    assert remix.Remix.build(records, HOME).gifs == ["https://tenor.com/view/a-1"]
    built = remix.Remix.build(records, HOME, nsfw_ok=True)
    # GIF links count from NSFW channels where those are allowed; friends' pictures never do
    assert built.gifs == ["https://tenor.com/view/a-1", "https://tenor.com/view/b-2"]
    # (channel, message): remix sources, fetched fresh when used; any SFW picture
    assert sorted(built.images) == [(5, 3), (5, 5)]
    assert "here is a long story about my day at work" in built.lines  # its text is still a line


def test_not_ready_until_enough_lines():
    built = remix.Remix.build([rec(i, f"line {i}") for i in range(10)], HOME)
    assert not built.ready and built.reply("hi", random.Random(1)) is None


# --- what comes out -----------------------------------------------------------------------

def test_stitches_are_real_words_jumping_between_real_lines(small):
    vocabulary = {w for ln in small.lines for w in ln.split()}
    rng = random.Random(3)
    for _ in range(200):
        text = small.stitch(None, rng)
        assert text is not None
        words = text.split()
        assert set(words) <= vocabulary and len(words) <= remix.MAX_WORDS
        assert text not in small.lines  # a new sentence, never a replay


def test_replays_are_short_real_lines(small):
    rng = random.Random(4)
    for _ in range(50):
        text = small.replay(None, rng)
        assert text in small.lines and len(text.split()) <= remix.SHORT_WORDS


def test_a_ping_word_can_steer_it(small):
    rng = random.Random(5)
    assert small.topic("will i be diamond belt again?", rng) in {"diamond", "belt"}
    assert small.topic("the and of", rng) is None  # stopwords only
    assert small.topic("zzz unknown words", rng) is None
    assert any("diamond" in (small.stitch("diamond", rng) or "") for _ in range(20))


def test_reply_mixes_kinds_and_chime_ins_get_text_only(small):
    small.gifs.extend(f"https://tenor.com/view/x-{i}" for i in range(remix.MIN_REACTIONS))
    rng = random.Random(6)
    kinds = {small.reply("hello there", rng).kind for _ in range(300)}
    assert {"stitch", "replay", "gif"} <= kinds
    assert {small.reply(None, rng, reactions=False).kind for _ in range(300)} <= {"stitch", "replay"}


def test_load_streams_the_newest_lines_of_one_server(tmp_path, monkeypatch):
    monkeypatch.setattr(remix, "MAX_LINES", 4)
    monkeypatch.setattr(remix, "MIN_LINES", 1)
    path = history.corpus_path(tmp_path, HOME)
    history.append(path, [rec(i, f"line {i}") for i in range(20, 0, -1)]  # oldest first in the file
                   + [rec(1, "line 1"), rec(0, "secret", guild=OTHER)])
    built = remix.Remix.load(path, HOME)
    assert sorted(built.lines) == ["line 1", "line 2", "line 3", "line 4"]  # the newest, each once
    assert remix.Remix.load(tmp_path / "missing.jsonl", HOME).lines == []


# --- the bot ------------------------------------------------------------------------------

def test_remix_config():
    cfg = lambda **kw: SimpleNamespace(**kw)  # noqa: E731
    assert bot.remix_config(cfg()) == (False, "remix is off")
    assert bot.remix_config(cfg(remix=True)) == (True, "ok")
    assert bot.remix_config(cfg(remix="maybe")) == (False, "remix isn't True or False")


def test_message_dict_has_the_id_for_dedup_and_pictures():
    m = SimpleNamespace(id=42, created_at=NOW, guild=SimpleNamespace(id=HOME, name="home"),
                        channel=SimpleNamespace(id=5, name="general"), webhook_id=None,
                        author=SimpleNamespace(id=7, bot=False, display_name="Pal"), content="hi", attachments=[])
    d = bot.message_dict(m)
    assert d["id"] == 42 and d["webhook"] is False and d["guild_id"] == HOME


def test_a_ping_goes_to_remix_unless_its_serious_or_asks_for_a_picture():
    src = inspect.getsource(bot.Nikobot.chat)
    remix_at = src.index("self.remix_reply(")
    assert src.index("safety.is_crisis(trigger.text)") < remix_at  # the crisis line still comes first
    assert src.index("self.remix_here(message.guild.id)") < remix_at
    assert "not safety.is_serious([trigger.text])" in src and "self.image_replies.asked(message" in src
    assert remix_at < src.index("self.generate(prompt")  # the LLM after it, for the rest


def test_remix_is_per_server_and_off_until_ready():
    nb = SimpleNamespace(remix_on=True, remixes={})
    assert bot.Nikobot.remix_here(nb, HOME) is None
    nb.remixes[HOME] = SimpleNamespace(ready=False)
    assert bot.Nikobot.remix_here(nb, HOME) is None
    nb.remixes[HOME] = SimpleNamespace(ready=True)
    assert bot.Nikobot.remix_here(nb, HOME) is nb.remixes[HOME]
    assert bot.Nikobot.remix_here(nb, OTHER) is None  # never another server's
    nb.remix_on = False
    assert bot.Nikobot.remix_here(nb, HOME) is None
    load = inspect.getsource(bot.Nikobot.load_remix)
    assert "history.corpus_path(DATA_DIR, guild_id), guild_id, nsfw_ok" in load


def test_chime_ins_from_remix_still_go_through_every_check():
    src = inspect.getsource(bot.Nikobot.maybe_chime)
    assert "current.reply(None, random, reactions=False)" in src
    assert src.index("current.reply(") < src.index("safety.has_slur(text)") < src.index("self.reply_clears(text)")


def test_pictures_are_never_reposted_only_remixed():
    # the owner, 2026-11-23: "nikobots images should be remixed images instead"
    assert not hasattr(bot.Nikobot, "send_remix_image")
    assert "image" not in inspect.getsource(remix.Remix.reply).replace("self.images", "")
    src = inspect.getsource(bot.Nikobot.remix_source)
    assert "remix_channel(source, guild.me, False)" in src  # never from an NSFW channel
    assert "not a.is_spoiler()" in src and "REMIX_IMAGE_BYTES" in src
    assert "self.remixes.get(guild.id)" in src and "guild.get_channel_or_thread(" in src  # this server's only


def test_a_server_picture_is_a_remix_source_and_the_rest_is_text(small):
    small.images.extend((5, i) for i in range(500))  # plenty of pictures: still never a reaction
    rng = random.Random(9)
    assert {small.reply("hi", rng).kind for _ in range(300)} <= {"stitch", "replay"}


def test_remix_reads_every_channel_the_bot_can_but_nsfw_only_where_allowed():
    # the owner, 2026-11-23: "All channels mix"
    import discord
    me = object()

    def channel(nsfw=False, view=True, history=True, kind=discord.ChannelType.text, broken=False):
        def permissions_for(member):
            assert member is me
            if broken:
                raise AttributeError("no parent")
            return SimpleNamespace(view_channel=view, read_message_history=history)
        return SimpleNamespace(is_nsfw=lambda: nsfw, permissions_for=permissions_for, type=kind)

    assert bot.remix_channel(channel(), me)  # role-gated or private: what counts is the bot can read it
    assert not bot.remix_channel(channel(view=False), me)
    assert not bot.remix_channel(channel(history=False), me)
    assert not bot.remix_channel(channel(nsfw=True), me)
    assert bot.remix_channel(channel(nsfw=True), me, nsfw_ok=True)
    assert not bot.remix_channel(channel(kind=discord.ChannelType.private_thread), me, nsfw_ok=True)
    assert not bot.remix_channel(channel(broken=True), me)


def test_history_uses_the_remix_fence_and_only_this_server():
    src = inspect.getsource(bot.Nikobot.history_channels)
    assert "remix_channel(channel, guild.me, nsfw_ok)" in src
    keep = inspect.getsource(bot.Nikobot.remember)
    assert "remix_channel(message.channel, guild.me, nsfw_ok)" in keep
    assert "history.keep(rec, guild.id)" in keep and "history.corpus_path(DATA_DIR, guild.id)" in keep
    run = inspect.getsource(bot.Nikobot.history_for)
    assert "message_dict, guild_id" in run


def test_lore_is_seeded_only_when_it_was_never_updated_or_wiped():
    src = inspect.getsource(bot.Nikobot.seed_lore)
    assert "store.current() or store.updated is not None" in src
    assert "self.lore_idle()" in src and "self.lore_update(guild_id, chat=chat)" in src
    assert "frozenset({guild_id})" in src


def test_the_image_copies_every_module():
    from pathlib import Path
    root = Path(bot.__file__).parent
    copied = set(next(ln for ln in (root / "Dockerfile").read_text().splitlines()
                      if ln.startswith("COPY bot.py")).split()[1:-1])
    modules = {p.name for p in root.glob("*.py")}
    assert modules <= copied, modules - copied


def test_too_few_reactions_means_none(small):
    # live 2026-11-23: one picture in two years would have come back every time
    small.images.append((5, 1))
    rng = random.Random(8)
    assert {small.reply("hi", rng).kind for _ in range(300)} <= {"stitch", "replay"}


def test_each_start_fetches_channels_it_hasnt_finished():
    src = inspect.getsource(bot.Nikobot.history_for)
    assert "while not state.done" not in src  # a finished server still picks up new channels
    assert "state.count > had" in src  # and the remix is rebuilt only when something came in


def test_lore_keeps_its_public_fence():
    seed = inspect.getsource(bot.Nikobot.seed_lore)
    assert "self.lore_channels(guild_id)" in seed
    assert "lore_channel(channel, guild.default_role, nsfw_ok)" in inspect.getsource(bot.Nikobot.lore_channels)


# --- making more sense (the owner, 2026-11-23: "slightly weight the messages towards
# something that makes more sense rather than just pulling random") ------------------

SENSE = ["the big red truck is mine", "we saw the big dog yesterday", "my truck broke down again",
         "pizza is the best food", "the dog ate my homework", "i love the big city lights",
         "cats are better than dogs honestly", "who wants pizza tonight", "the city is so loud",
         "red is a great color", "my homework is due tomorrow", "that game was so good",
         "dogs are loud at night", "the game tonight is gonna be wild", "big if true"]


@pytest.fixture
def sense(monkeypatch):
    monkeypatch.setattr(remix, "MIN_LINES", 5)
    return remix.Remix.build([rec(i, t) for i, t in enumerate(SENSE)], HOME)


def test_content_words_skip_stopwords_and_short_words():
    assert remix.content_words("Is the PIZZA good, or what?") == {"pizza", "good"}
    assert remix.content_words(None) == set()


def test_replies_lean_toward_the_ping_but_stay_random(sense):
    def share(ping, n=300):
        rng = random.Random(12)
        texts = [sense.stitch(None, rng, ping) for _ in range(n)]
        return sum("truck" in t for t in texts) / n, len(set(texts))
    leaned, variety = share("is my truck ok")
    baseline, _ = share(None)
    assert leaned > baseline + 0.1  # weighted toward the ping...
    assert variety > 20  # ...but still a draw, not one fixed answer


def test_replays_lean_toward_the_ping(sense):
    rng = random.Random(13)
    picks = [sense.replay(None, rng, "pizza time") for _ in range(200)]
    assert sum("pizza" in p for p in picks) > 60 and len(set(picks)) > 3


def test_joins_prefer_a_two_word_overlap(sense):
    rng = random.Random(14)
    current = "i love the big city lights".split()
    joins = [sense._join(current, 3, {5}, rng) for _ in range(30)]  # jump at "big", after "the"
    assert all(j is not None for j in joins)
    for other, pos, smooth in joins:
        words = sense.lines[other].split()
        assert remix.key(words[pos]) == "big"
        if smooth:
            assert remix.key(words[pos - 1]) == "the"
    assert any(smooth for _, _, smooth in joins)


# --- emoji reactions (the owner, 2026-11-23: "it should also sometimes react to messages") ---

def test_emoji_pattern():
    text = "lol 😂 <:pog:123456789012345678> 🇺🇸 👍🏽 👨‍👩‍👧 <a:dance:123456789012345678>"
    assert remix.EMOJI.findall(text) == ["😂", "<:pog:123456789012345678>", "🇺🇸", "👍🏽", "👨‍👩‍👧",
                                         "<a:dance:123456789012345678>"]


def test_react_emoji_leans_toward_emoji_used_next_to_the_words(monkeypatch):
    monkeypatch.setattr(remix, "MIN_LINES", 1)
    lines = [rec(1, "pizza time 🍕"), rec(2, "more pizza 🍕🍕"), rec(3, "that game was wild 😂"),
             rec(4, "lmao 😂"), rec(5, "no emoji here")]
    built = remix.Remix.build(lines, HOME)
    assert built.emoji["🍕"] == 2 and built.emoji["😂"] == 2  # once per line
    rng = random.Random(15)
    picks = [built.react_emoji("who wants pizza", rng) for _ in range(200)]
    assert picks.count("🍕") > 150  # related ones mostly, the server's favourites sometimes
    assert set(picks) <= {"🍕", "😂"}
    assert remix.Remix(HOME).react_emoji("hi", rng) is None


def test_react_config():
    cfg = lambda **kw: SimpleNamespace(**kw)  # noqa: E731
    assert bot.react_config(cfg()) == (0.0, "no react_chance")
    assert bot.react_config(cfg(react_chance=0.03)) == (0.03, "ok")
    assert bot.react_config(cfg(react_chance=0)) == (0.0, "react_chance is 0")
    assert bot.react_config(cfg(react_chance=0.9))[0] == 0.0
    assert bot.react_config(cfg(react_chance="lots")) == (0.0, "react_chance isn't a number")


def _react_bot(current, chance=1.0):
    return SimpleNamespace(react_chance=chance, remix_here=lambda gid: current if gid == HOME else None,
                           react_last={})


def _react_msg(text, emojis=(), channel=5):
    added = []

    async def add_reaction(e):
        added.append(e)
    return SimpleNamespace(guild=SimpleNamespace(id=HOME, emojis=list(emojis)), channel=SimpleNamespace(id=channel),
                           content=text, add_reaction=add_reaction), added


def test_reactions_are_their_own_roll_with_a_cooldown_and_skip_serious(monkeypatch):
    import asyncio
    monkeypatch.setattr(remix, "MIN_LINES", 1)
    current = remix.Remix.build([rec(1, "pizza 🍕"), rec(2, "ok <:pog:123456789012345678>")], HOME)
    nb = _react_bot(current)
    msg, added = _react_msg("pizza night")
    asyncio.run(bot.Nikobot.maybe_react(nb, msg))
    assert added and added[0] in ("🍕",) or isinstance(added[0], SimpleNamespace)
    again, more = _react_msg("pizza again")
    asyncio.run(bot.Nikobot.maybe_react(nb, again))
    assert more == []  # one per channel per cooldown
    sad, none = _react_msg("my grandma died in the hospital", channel=6)
    asyncio.run(bot.Nikobot.maybe_react(nb, sad))
    assert none == []  # never on serious news
    off, nothing = _react_msg("pizza", channel=7)
    asyncio.run(bot.Nikobot.maybe_react(_react_bot(current, chance=0.0), off))
    assert nothing == []


def test_a_custom_emoji_is_only_used_if_the_server_still_has_it(monkeypatch):
    import asyncio
    monkeypatch.setattr(remix, "MIN_LINES", 1)
    current = remix.Remix.build([rec(1, "gg <:pog:123456789012345678>")], HOME)
    gone, added = _react_msg("gg")
    asyncio.run(bot.Nikobot.maybe_react(_react_bot(current), gone))
    assert added == []  # its only emoji is gone from the server
    pog = SimpleNamespace(id=123456789012345678, available=True)
    here, added = _react_msg("gg", emojis=[pog])
    asyncio.run(bot.Nikobot.maybe_react(_react_bot(current), here))
    assert added == [pog]


def test_every_message_gets_the_reaction_roll_before_any_reply():
    src = inspect.getsource(bot.Nikobot.on_message)
    assert src.index("self.process_commands(message)") < src.index("self.maybe_react(message)") < src.index("self.chat(message)")


def test_wordle_grids_dont_make_squares_the_favourite_emoji(monkeypatch):
    monkeypatch.setattr(remix, "MIN_LINES", 1)
    built = remix.Remix.build([rec(1, "wordle 3/6 🟩🟩🟨⬛🟩"), rec(2, "😂😂😂 lol")], HOME)
    assert dict(built.emoji) == {"😂": 1}  # once per line, no grid squares


def test_remix_replies_only_have_a_spam_guard_and_crisis_comes_first():
    # live 2026-11-23: a second ping 17 s after the first was ignored by the LLM-era 20 s cooldown
    assert bot.REMIX_COOLDOWN_S <= 5 < bot.CHAT_COOLDOWN_S
    src = inspect.getsource(bot.Nikobot.chat)
    assert src.index("safety.is_crisis(trigger.text)") < src.index("cooldown.allow(")
    assert "(self.remix_cooldown, REMIX_COOLDOWN_S) if remixing else (self.cooldown, CHAT_COOLDOWN_S)" in src
    assert src.index("cooldown.allow(") < src.index("self.remix_reply(") < src.index("self.generate(prompt")


# --- never the ping back (live 2026-11-23: "how do I get hacks in gta" -> itself) ----

def test_echoes():
    assert remix.echoes("how do I get hacks in gta", "how do I get hacks in gta")
    assert remix.echoes("How do i get HACKS in GTA?", "how do I get hacks in gta")
    assert remix.echoes("lol how do I get hacks in gta 5", "how do I get hacks in gta")
    assert remix.echoes("get gta hacks", "how do I get hacks in gta")  # the same meaning words
    assert not remix.echoes("i got banned in gta for hacks lmao", "how do I get hacks in gta")
    assert not remix.echoes("pizza", "how do I get hacks in gta")
    assert not remix.echoes("", "hi") and not remix.echoes("hi", None)


def test_a_ping_is_never_answered_with_itself(monkeypatch):
    monkeypatch.setattr(remix, "MIN_LINES", 5)
    lines = SENSE + ["how do I get hacks in gta", "gta hacks are cringe", "i got banned in gta once"]
    built = remix.Remix.build([rec(i, t) for i, t in enumerate(lines)], HOME)
    rng = random.Random(16)
    for _ in range(300):
        r = built.reply("how do I get hacks in gta", rng, reactions=False)
        assert not remix.echoes(r.text, "how do I get hacks in gta"), r.text


def test_a_ping_isnt_added_to_the_live_remix():
    src = inspect.getsource(bot.Nikobot.remember)
    assert "history.append(" in src and "not self.addressed(message)" in src
    assert src.index("history.append(") < src.index("not self.addressed(message)")


# --- emoji in replies (the owner, 2026-11-23: "more emojis in messages please!") -----

def test_replies_get_the_servers_emoji_about_half_the_time(monkeypatch):
    monkeypatch.setattr(remix, "MIN_LINES", 1)
    current = remix.Remix.build([rec(1, "pizza 🍕"), rec(2, "gg <:pog:123456789012345678>"), rec(3, "lmao 😭")], HOME)
    pog = SimpleNamespace(id=123456789012345678, available=True, __str__=lambda self: "<:pog:123456789012345678>")
    guild = SimpleNamespace(emojis=[])  # pog is gone from the server
    outs = [bot.with_emoji("who wants pizza", current, guild, "pizza") for _ in range(400)]
    with_one = [o for o in outs if o != "who wants pizza"]
    assert 120 < len(with_one) < 280  # about half
    assert all("pog" not in o for o in outs)  # a custom one only while the server has it
    tails = {o.split(" ")[-1] for o in with_one}
    assert tails <= {"🍕", "🍕🍕", "🍕🍕🍕", "😭", "😭😭", "😭😭😭"} and any(len(t) > 1 for t in tails)
    assert bot.with_emoji("already 😂", current, guild, "x") == "already 😂"  # it has one


def test_remix_replies_and_chime_ins_get_emoji_but_gifs_dont():
    src = inspect.getsource(bot.Nikobot.remix_reply)
    assert 'if reply.kind != "gif":' in src and "with_emoji(text, current, message.guild" in src
    assert "with_emoji(picked.text" in inspect.getsource(bot.Nikobot.maybe_chime)
    assert "pick_emoji(current, message.guild, text)" in inspect.getsource(bot.Nikobot.maybe_react)


# --- stickers (the owner, 2026-12-05: "nikobot should be able to use stickers (limited
# to stickers from the server it is messaging in of course)") ------------------------

def _sticker(i, name, tag="", guild=HOME, available=True):
    return SimpleNamespace(id=i, name=name, emoji=tag, guild_id=guild, available=available)


# the shape of one server's set on 2026-12-05 (made-up names, no ids)
CATS = [_sticker(1, "CatSleep", "sleeping"), _sticker(2, "CatDrink", "tropical_drink"),
        _sticker(3, "CatCry", "crying_cat_face"), _sticker(4, "CatFire", "fire"),
        _sticker(5, "DogSleep", "sleeping")]


def test_sticker_words_split_names_and_tags():
    assert remix.sticker_words(_sticker(1, "CatSleep", "sleeping")) == {"cat", "sleep", "sleeping"}
    assert remix.sticker_words(_sticker(2, "Frog in a jar", "drooling_face")) == {"frog", "jar", "drooling", "face"}
    assert remix.sticker_words(_sticker(3, "Blank stare", "123456789012345678")) == {"blank", "stare"}
    assert remix.sticker_words(_sticker(4, "Smoke Break", "🚬")) == {"smoke", "break"}


def test_related_stickers_lean_on_meaning_words():
    names = lambda found: [s.name for s in found]  # noqa: E731
    assert names(remix.related_stickers(CATS, "im so sleepy")) == ["CatSleep", "DogSleep"]
    assert names(remix.related_stickers(CATS, "why are you crying")) == ["CatCry"]
    assert names(remix.related_stickers(CATS, "this is fire")) == ["CatFire"]
    assert remix.related_stickers(CATS, "cat what's up") == []  # fits most of them: says nothing
    assert remix.related_stickers(CATS, "what category is it") == []  # "cat" is too far from "category"
    weed = [_sticker(9, "Smoke Break", "🚬"), _sticker(8, "lounge", "stuck_out_tongue")]
    assert names(remix.related_stickers(weed, "time for a 🚬")) == ["Smoke Break"]
    assert remix.related_stickers([], "sleepy") == []


def test_pick_sticker_odds():
    rng = random.Random(21)
    asked = [remix.pick_sticker(CATS, "send a sticker", rng) for _ in range(100)]
    assert all(s is not None for s in asked)  # asked for one: always
    sleepy = [remix.pick_sticker(CATS, "send a sleepy sticker", rng) for _ in range(100)]
    assert {s.name for s in sleepy} == {"CatSleep", "DogSleep"}
    hinted = [remix.pick_sticker(CATS, "so sleepy rn", rng) for _ in range(1000)]
    got = [s for s in hinted if s is not None]
    assert 300 < len(got) < 500 and {s.name for s in got} == {"CatSleep", "DogSleep"}
    plain = [remix.pick_sticker(CATS, "what do you think about trains", rng) for _ in range(2000)]
    assert 50 < sum(s is not None for s in plain) < 160  # about 5%
    answered = [remix.pick_sticker(CATS, "", rng, got_one=True) for _ in range(1000)]
    assert 300 < sum(s is not None for s in answered) < 500  # a sticker ping: a sticker back, often
    assert remix.pick_sticker([], "send a sticker", rng) is None


def test_pick_sticker_avoids_the_last_one_while_others_are_left():
    rng = random.Random(22)
    picks = {remix.pick_sticker(CATS, "sticker pls", rng, avoid={1, 2}).id for _ in range(200)}
    assert picks == {3, 4, 5}
    only = [_sticker(7, "Lonely")]
    assert remix.pick_sticker(only, "sticker", rng, avoid={7}).id == 7  # the only one: still sent


def test_only_this_servers_own_sendable_stickers():
    guild = SimpleNamespace(id=HOME, stickers=[_sticker(1, "Mine"), _sticker(2, "Theirs", guild=OTHER),
                                               _sticker(3, "Locked", available=False)])
    assert [s.name for s in bot.server_stickers(guild)] == ["Mine"]
    assert bot.server_stickers(SimpleNamespace(id=HOME)) == []
    assert bot.server_stickers(None) == []


def _sticker_bot(sent, fail=False):
    async def send_sticker(channel, sticker, reply_to):
        if fail:
            return False
        sent.append(("sticker", sticker.name))
        return True

    async def send(channel, text, reply_to):
        sent.append(("text", text))

    nb = SimpleNamespace(user=SimpleNamespace(id=1), sticker_last={}, image_replies=None,
                         send_sticker=send_sticker, send=send)
    nb.sticker_for = lambda m: bot.Nikobot.sticker_for(nb, m)
    return nb


def _sticker_ping(content, stickers=(), guild_stickers=CATS):
    class Typing:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False
    return SimpleNamespace(content=content, stickers=list(stickers),
                           guild=SimpleNamespace(id=HOME, stickers=list(guild_stickers), emojis=[]),
                           channel=SimpleNamespace(typing=Typing))


def test_a_ping_asking_for_a_sticker_gets_this_servers_sticker(monkeypatch):
    import asyncio
    import persona
    monkeypatch.setattr(remix, "MIN_LINES", 1)
    monkeypatch.setattr(bot, "REMIX_DELAY_S", (0, 0))
    current = remix.Remix.build([rec(i, f"line number {i} about trains") for i in range(5)], HOME)
    sent = []
    nb = _sticker_bot(sent)
    msg = _sticker_ping("<@1> send a sleepy sticker")
    asyncio.run(bot.Nikobot.remix_reply(nb, msg, current, persona.Line("Pal", "send a sleepy sticker")))
    assert sent and sent[0][0] == "sticker" and sent[0][1] in ("CatSleep", "DogSleep")
    assert nb.sticker_last[HOME] in (1, 5)
    # no stickers in this server: a line instead, never another server's
    sent.clear()
    bare = _sticker_ping("<@1> send a sticker", guild_stickers=[_sticker(9, "Theirs", guild=OTHER)])
    asyncio.run(bot.Nikobot.remix_reply(nb, bare, current, persona.Line("Pal", "send a sticker")))
    assert sent and sent[0][0] == "text"
    # Discord refused it: a line instead
    sent.clear()
    refused = _sticker_bot(sent, fail=True)
    asyncio.run(bot.Nikobot.remix_reply(refused, msg, current, persona.Line("Pal", "send a sleepy sticker")))
    assert sent and sent[0][0] == "text"


def test_stickers_are_ping_replies_only():
    assert "sticker" not in inspect.getsource(bot.Nikobot.maybe_chime)
    assert "sticker" not in inspect.getsource(bot.Nikobot.maybe_react)
    src = inspect.getsource(bot.Nikobot.sticker_for)
    assert "server_stickers(guild)" in src
