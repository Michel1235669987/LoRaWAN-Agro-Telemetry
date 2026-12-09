"""Canales AU915 y selección sin transmisión ni acceso al broker."""

from dataclasses import FrozenInstanceError, replace
from pathlib import Path

import pytest
import yaml

from simulator.au915 import (
    ASSOCIATED_500KHZ_CHANNEL,
    DEFAULT_UPLINK_CHANNELS,
    AU915Channel,
    ChannelSelector,
    get_uplink_channels,
    select_channels,
)


def test_initial_block_frequencies_and_bandwidth():
    channels = get_uplink_channels()
    assert len(channels) == 8
    assert [c.channel_index for c in channels] == list(range(8, 16))
    assert [c.frequency_mhz for c in channels] == pytest.approx([
        916.8, 917.0, 917.2, 917.4, 917.6, 917.8, 918.0, 918.2,
    ])
    assert all(c.bandwidth_hz == 125000 and c.enabled for c in channels)
    for left, right in zip(channels, channels[1:]):
        assert (right.frequency_mhz - left.frequency_mhz) * 1000 == pytest.approx(200)


def test_associated_500khz_channel_is_separate_and_disabled():
    assert ASSOCIATED_500KHZ_CHANNEL == AU915Channel(65, 917.5, 500000, False)
    assert ASSOCIATED_500KHZ_CHANNEL not in DEFAULT_UPLINK_CHANNELS
    assert all(c.bandwidth_hz == 125000 for c in select_channels(576, seed=42))


def test_configurable_uplink_channels():
    channels = get_uplink_channels([15, 8, 10])
    assert [c.channel_index for c in channels] == [15, 8, 10]
    assert {c.channel_index for c in select_channels(100, channels, seed=42)} == {8, 10, 15}
    # Otro bloque requiere una elección explícita, sin cambiar el inicial.
    assert get_uplink_channels([0])[0] == AU915Channel(0, 915.2, 125000)
    assert get_uplink_channels([63])[0] == AU915Channel(63, 927.8, 125000)
    assert get_uplink_channels([71])[0] == AU915Channel(71, 927.1, 500000)
    assert len(DEFAULT_UPLINK_CHANNELS) == 8


def test_seed_reproduces_entire_sequence():
    first = select_channels(576, seed=2026)
    assert first == select_channels(576, seed=2026)
    assert first != select_channels(576, seed=2027)
    assert len({c.channel_index for c in first}) == 8


def test_selector_keeps_rng_state_across_transmissions():
    selector = ChannelSelector(seed=42)
    assert [selector.select_channel() for _ in range(50)] == select_channels(50, seed=42)


def test_round_robin_wraps_in_configured_order():
    channels = get_uplink_channels([15, 8, 10])
    result = select_channels(8, channels, mode="round_robin")
    assert [c.channel_index for c in result] == [15, 8, 10, 15, 8, 10, 15, 8]


@pytest.mark.parametrize("mode", ["random", "round_robin"])
def test_disabled_channels_are_never_selected(mode):
    channels = tuple(replace(c, enabled=c.channel_index in (9, 12))
                     for c in DEFAULT_UPLINK_CHANNELS) + (ASSOCIATED_500KHZ_CHANNEL,)
    result = select_channels(100, channels, mode=mode, seed=42)
    assert {c.channel_index for c in result} == {9, 12}


def test_one_enabled_channel_and_zero_selections():
    channel = get_uplink_channels([8])[0]
    assert select_channels(10, [channel], seed=42) == [channel] * 10
    assert select_channels(0) == []


@pytest.mark.parametrize("channels", [[], [ASSOCIATED_500KHZ_CHANNEL]])
def test_selector_requires_enabled_channels(channels):
    with pytest.raises(ValueError):
        ChannelSelector(channels)


def test_builder_rejects_empty_channels():
    with pytest.raises(ValueError):
        get_uplink_channels([])


@pytest.mark.parametrize("index", [-1, 72, 100])
def test_rejects_out_of_range_channel(index):
    with pytest.raises(ValueError):
        get_uplink_channels([index])
    with pytest.raises(ValueError):
        AU915Channel(index, 916.8, 125000)


@pytest.mark.parametrize("index", [True, 8.0, "8", None])
def test_rejects_invalid_channel_index_type(index):
    with pytest.raises(TypeError):
        get_uplink_channels([index])


@pytest.mark.parametrize("channels", [[8], [None], ["8"]])
def test_selector_requires_channel_objects(channels):
    with pytest.raises(TypeError):
        ChannelSelector(channels)


def test_rejects_duplicates():
    with pytest.raises(ValueError):
        get_uplink_channels([8, 8])
    with pytest.raises(ValueError):
        ChannelSelector([DEFAULT_UPLINK_CHANNELS[0]] * 2)


@pytest.mark.parametrize("field", ["frequency_mhz", "bandwidth_hz"])
@pytest.mark.parametrize("value", [float("nan"), float("inf"), -float("inf"), 0, -1])
def test_rejects_invalid_radio_values(field, value):
    with pytest.raises(ValueError):
        replace(DEFAULT_UPLINK_CHANNELS[0], **{field: value})


@pytest.mark.parametrize("field", ["frequency_mhz", "bandwidth_hz"])
@pytest.mark.parametrize("value", [None, True, "125000", 1j])
def test_rejects_invalid_radio_types(field, value):
    with pytest.raises(TypeError):
        replace(DEFAULT_UPLINK_CHANNELS[0], **{field: value})


@pytest.mark.parametrize("updates", [{"frequency_mhz": 917.0}, {"bandwidth_hz": 500000}])
def test_channel_parameters_must_match_au915_index(updates):
    with pytest.raises(ValueError):
        replace(DEFAULT_UPLINK_CHANNELS[0], **updates)


@pytest.mark.parametrize("value", [1, "true", None])
def test_enabled_must_be_boolean(value):
    with pytest.raises(TypeError):
        replace(DEFAULT_UPLINK_CHANNELS[0], enabled=value)


def test_channels_are_immutable():
    with pytest.raises(FrozenInstanceError):
        DEFAULT_UPLINK_CHANNELS[0].enabled = False


@pytest.mark.parametrize("mode", ["invalid", "", None])
def test_rejects_unknown_selection_mode(mode):
    with pytest.raises(ValueError):
        ChannelSelector(mode=mode)


@pytest.mark.parametrize("seed, error", [(-1, ValueError), (True, TypeError),
                                         (1.5, TypeError), ("42", TypeError)])
def test_rejects_invalid_seed(seed, error):
    with pytest.raises(error):
        ChannelSelector(seed=seed)


@pytest.mark.parametrize("count, error", [(-1, ValueError), (True, TypeError),
                                          (1.5, TypeError), (None, TypeError)])
def test_rejects_invalid_count(count, error):
    with pytest.raises(error):
        select_channels(count)


def test_realistic_yaml_contains_explicit_initial_parameters():
    path = Path(__file__).resolve().parents[1] / "config" / "simulation_realistic.yaml"
    config = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert config["profile"] == "realistic"
    assert config["radio"] == dict(region="AU915", spreading_factor=7,
                                   bandwidth_hz=125000, coding_rate="4/5", tx_power_dbm=14)
    assert config["propagation"] == dict(model="log_distance", reference_distance_m=1.0,
                                         path_loss_exponent=3.5)
    assert config["channel"] == dict(shadowing_sigma_db=4.47, noise_figure_db=6.0)
    assert config["geometry"] == dict(node_height_m=1.5, gateway_height_m=15.0)
    channels = get_uplink_channels(config["au915"]["enabled_channels"])
    assert channels == DEFAULT_UPLINK_CHANNELS
    assert AU915Channel(**config["au915"]["associated_500khz_channel"]) == ASSOCIATED_500KHZ_CHANNEL
