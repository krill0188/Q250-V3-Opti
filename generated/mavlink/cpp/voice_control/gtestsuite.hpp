/** @file
 *  @brief MAVLink comm testsuite protocol generated from voice_control.xml
 *  @see http://mavlink.org
 */

#pragma once

#include <gtest/gtest.h>
#include "voice_control.hpp"

#ifdef TEST_INTEROP
using namespace mavlink;
#undef MAVLINK_HELPER
#include "mavlink.h"
#endif


TEST(voice_control, VOICE_COMMAND)
{
    mavlink::mavlink_message_t msg;
    mavlink::MsgMap map1(msg);
    mavlink::MsgMap map2(msg);

    mavlink::voice_control::msg::VOICE_COMMAND packet_in{};
    packet_in.timestamp_ms = 963497464;
    packet_in.command_text = to_char_array("WXYZABCDEFGHIJKLMNOPQRSTUVWXYZABCDEFGHIJKLMNOPQRSTUVWXYZABCDEFGHIJKLMNOPQRSTUVWXYZABCDEFGHIJKLMNOPQRSTUVWXYZABCDEFGHIJKLMNOPQRS");
    packet_in.parsed_action = to_char_array("UVWXYZABCDEFGHIJKLMNOPQRSTUVWXY");
    packet_in.params = {{ 45.0, 46.0, 47.0, 48.0, 49.0, 50.0, 51.0, 52.0, 53.0, 54.0 }};
    packet_in.param_count = 117;
    packet_in.confidence = 325.0;
    packet_in.is_final = 184;
    packet_in.command_id = 251;

    mavlink::voice_control::msg::VOICE_COMMAND packet1{};
    mavlink::voice_control::msg::VOICE_COMMAND packet2{};

    packet1 = packet_in;

    //std::cout << packet1.to_yaml() << std::endl;

    packet1.serialize(map1);

    mavlink::mavlink_finalize_message(&msg, 1, 1, packet1.MIN_LENGTH, packet1.LENGTH, packet1.CRC_EXTRA);

    packet2.deserialize(map2);

    EXPECT_EQ(packet1.timestamp_ms, packet2.timestamp_ms);
    EXPECT_EQ(packet1.command_text, packet2.command_text);
    EXPECT_EQ(packet1.parsed_action, packet2.parsed_action);
    EXPECT_EQ(packet1.params, packet2.params);
    EXPECT_EQ(packet1.param_count, packet2.param_count);
    EXPECT_EQ(packet1.confidence, packet2.confidence);
    EXPECT_EQ(packet1.is_final, packet2.is_final);
    EXPECT_EQ(packet1.command_id, packet2.command_id);
}

#ifdef TEST_INTEROP
TEST(voice_control_interop, VOICE_COMMAND)
{
    mavlink_message_t msg;

    // to get nice print
    memset(&msg, 0, sizeof(msg));

    mavlink_voice_command_t packet_c {
         963497464, { 45.0, 46.0, 47.0, 48.0, 49.0, 50.0, 51.0, 52.0, 53.0, 54.0 }, 325.0, "WXYZABCDEFGHIJKLMNOPQRSTUVWXYZABCDEFGHIJKLMNOPQRSTUVWXYZABCDEFGHIJKLMNOPQRSTUVWXYZABCDEFGHIJKLMNOPQRSTUVWXYZABCDEFGHIJKLMNOPQRS", "UVWXYZABCDEFGHIJKLMNOPQRSTUVWXY", 117, 184, 251
    };

    mavlink::voice_control::msg::VOICE_COMMAND packet_in{};
    packet_in.timestamp_ms = 963497464;
    packet_in.command_text = to_char_array("WXYZABCDEFGHIJKLMNOPQRSTUVWXYZABCDEFGHIJKLMNOPQRSTUVWXYZABCDEFGHIJKLMNOPQRSTUVWXYZABCDEFGHIJKLMNOPQRSTUVWXYZABCDEFGHIJKLMNOPQRS");
    packet_in.parsed_action = to_char_array("UVWXYZABCDEFGHIJKLMNOPQRSTUVWXY");
    packet_in.params = {{ 45.0, 46.0, 47.0, 48.0, 49.0, 50.0, 51.0, 52.0, 53.0, 54.0 }};
    packet_in.param_count = 117;
    packet_in.confidence = 325.0;
    packet_in.is_final = 184;
    packet_in.command_id = 251;

    mavlink::voice_control::msg::VOICE_COMMAND packet2{};

    mavlink_msg_voice_command_encode(1, 1, &msg, &packet_c);

    // simulate message-handling callback
    [&packet2](const mavlink_message_t *cmsg) {
        MsgMap map2(cmsg);

        packet2.deserialize(map2);
    } (&msg);

    EXPECT_EQ(packet_in.timestamp_ms, packet2.timestamp_ms);
    EXPECT_EQ(packet_in.command_text, packet2.command_text);
    EXPECT_EQ(packet_in.parsed_action, packet2.parsed_action);
    EXPECT_EQ(packet_in.params, packet2.params);
    EXPECT_EQ(packet_in.param_count, packet2.param_count);
    EXPECT_EQ(packet_in.confidence, packet2.confidence);
    EXPECT_EQ(packet_in.is_final, packet2.is_final);
    EXPECT_EQ(packet_in.command_id, packet2.command_id);

#ifdef PRINT_MSG
    PRINT_MSG(msg);
#endif
}
#endif

TEST(voice_control, VOICE_STATUS)
{
    mavlink::mavlink_message_t msg;
    mavlink::MsgMap map1(msg);
    mavlink::MsgMap map2(msg);

    mavlink::voice_control::msg::VOICE_STATUS packet_in{};
    packet_in.timestamp_ms = 963497464;
    packet_in.vad_active = 77;
    packet_in.asr_active = 144;
    packet_in.current_model = to_char_array("ABCDEFGHIJKLMNOPQRSTUVWXYZABCDE");
    packet_in.cpu_usage = 45.0;
    packet_in.memory_usage_mb = 73.0;
    packet_in.commands_processed = 963498088;
    packet_in.commands_failed = 963498296;
    packet_in.last_latency_ms = 157.0;

    mavlink::voice_control::msg::VOICE_STATUS packet1{};
    mavlink::voice_control::msg::VOICE_STATUS packet2{};

    packet1 = packet_in;

    //std::cout << packet1.to_yaml() << std::endl;

    packet1.serialize(map1);

    mavlink::mavlink_finalize_message(&msg, 1, 1, packet1.MIN_LENGTH, packet1.LENGTH, packet1.CRC_EXTRA);

    packet2.deserialize(map2);

    EXPECT_EQ(packet1.timestamp_ms, packet2.timestamp_ms);
    EXPECT_EQ(packet1.vad_active, packet2.vad_active);
    EXPECT_EQ(packet1.asr_active, packet2.asr_active);
    EXPECT_EQ(packet1.current_model, packet2.current_model);
    EXPECT_EQ(packet1.cpu_usage, packet2.cpu_usage);
    EXPECT_EQ(packet1.memory_usage_mb, packet2.memory_usage_mb);
    EXPECT_EQ(packet1.commands_processed, packet2.commands_processed);
    EXPECT_EQ(packet1.commands_failed, packet2.commands_failed);
    EXPECT_EQ(packet1.last_latency_ms, packet2.last_latency_ms);
}

#ifdef TEST_INTEROP
TEST(voice_control_interop, VOICE_STATUS)
{
    mavlink_message_t msg;

    // to get nice print
    memset(&msg, 0, sizeof(msg));

    mavlink_voice_status_t packet_c {
         963497464, 45.0, 73.0, 963498088, 963498296, 157.0, 77, 144, "ABCDEFGHIJKLMNOPQRSTUVWXYZABCDE"
    };

    mavlink::voice_control::msg::VOICE_STATUS packet_in{};
    packet_in.timestamp_ms = 963497464;
    packet_in.vad_active = 77;
    packet_in.asr_active = 144;
    packet_in.current_model = to_char_array("ABCDEFGHIJKLMNOPQRSTUVWXYZABCDE");
    packet_in.cpu_usage = 45.0;
    packet_in.memory_usage_mb = 73.0;
    packet_in.commands_processed = 963498088;
    packet_in.commands_failed = 963498296;
    packet_in.last_latency_ms = 157.0;

    mavlink::voice_control::msg::VOICE_STATUS packet2{};

    mavlink_msg_voice_status_encode(1, 1, &msg, &packet_c);

    // simulate message-handling callback
    [&packet2](const mavlink_message_t *cmsg) {
        MsgMap map2(cmsg);

        packet2.deserialize(map2);
    } (&msg);

    EXPECT_EQ(packet_in.timestamp_ms, packet2.timestamp_ms);
    EXPECT_EQ(packet_in.vad_active, packet2.vad_active);
    EXPECT_EQ(packet_in.asr_active, packet2.asr_active);
    EXPECT_EQ(packet_in.current_model, packet2.current_model);
    EXPECT_EQ(packet_in.cpu_usage, packet2.cpu_usage);
    EXPECT_EQ(packet_in.memory_usage_mb, packet2.memory_usage_mb);
    EXPECT_EQ(packet_in.commands_processed, packet2.commands_processed);
    EXPECT_EQ(packet_in.commands_failed, packet2.commands_failed);
    EXPECT_EQ(packet_in.last_latency_ms, packet2.last_latency_ms);

#ifdef PRINT_MSG
    PRINT_MSG(msg);
#endif
}
#endif

TEST(voice_control, VOICE_FEEDBACK)
{
    mavlink::mavlink_message_t msg;
    mavlink::MsgMap map1(msg);
    mavlink::MsgMap map2(msg);

    mavlink::voice_control::msg::VOICE_FEEDBACK packet_in{};
    packet_in.timestamp_ms = 963497464;
    packet_in.feedback_type = 29;
    packet_in.command_id = 96;
    packet_in.message = to_char_array("KLMNOPQRSTUVWXYZABCDEFGHIJKLMNOPQRSTUVWXYZABCDEFGHIJKLMNOPQRSTU");
    packet_in.progress = 45.0;

    mavlink::voice_control::msg::VOICE_FEEDBACK packet1{};
    mavlink::voice_control::msg::VOICE_FEEDBACK packet2{};

    packet1 = packet_in;

    //std::cout << packet1.to_yaml() << std::endl;

    packet1.serialize(map1);

    mavlink::mavlink_finalize_message(&msg, 1, 1, packet1.MIN_LENGTH, packet1.LENGTH, packet1.CRC_EXTRA);

    packet2.deserialize(map2);

    EXPECT_EQ(packet1.timestamp_ms, packet2.timestamp_ms);
    EXPECT_EQ(packet1.feedback_type, packet2.feedback_type);
    EXPECT_EQ(packet1.command_id, packet2.command_id);
    EXPECT_EQ(packet1.message, packet2.message);
    EXPECT_EQ(packet1.progress, packet2.progress);
}

#ifdef TEST_INTEROP
TEST(voice_control_interop, VOICE_FEEDBACK)
{
    mavlink_message_t msg;

    // to get nice print
    memset(&msg, 0, sizeof(msg));

    mavlink_voice_feedback_t packet_c {
         963497464, 45.0, 29, 96, "KLMNOPQRSTUVWXYZABCDEFGHIJKLMNOPQRSTUVWXYZABCDEFGHIJKLMNOPQRSTU"
    };

    mavlink::voice_control::msg::VOICE_FEEDBACK packet_in{};
    packet_in.timestamp_ms = 963497464;
    packet_in.feedback_type = 29;
    packet_in.command_id = 96;
    packet_in.message = to_char_array("KLMNOPQRSTUVWXYZABCDEFGHIJKLMNOPQRSTUVWXYZABCDEFGHIJKLMNOPQRSTU");
    packet_in.progress = 45.0;

    mavlink::voice_control::msg::VOICE_FEEDBACK packet2{};

    mavlink_msg_voice_feedback_encode(1, 1, &msg, &packet_c);

    // simulate message-handling callback
    [&packet2](const mavlink_message_t *cmsg) {
        MsgMap map2(cmsg);

        packet2.deserialize(map2);
    } (&msg);

    EXPECT_EQ(packet_in.timestamp_ms, packet2.timestamp_ms);
    EXPECT_EQ(packet_in.feedback_type, packet2.feedback_type);
    EXPECT_EQ(packet_in.command_id, packet2.command_id);
    EXPECT_EQ(packet_in.message, packet2.message);
    EXPECT_EQ(packet_in.progress, packet2.progress);

#ifdef PRINT_MSG
    PRINT_MSG(msg);
#endif
}
#endif

TEST(voice_control, VOICE_WAYPOINT)
{
    mavlink::mavlink_message_t msg;
    mavlink::MsgMap map1(msg);
    mavlink::MsgMap map2(msg);

    mavlink::voice_control::msg::VOICE_WAYPOINT packet_in{};
    packet_in.timestamp_ms = 963497464;
    packet_in.seq = 18067;
    packet_in.label = to_char_array("UVWXYZABCDEFGHIJKLMNOPQRSTUVWXY");
    packet_in.lat = 963497672;
    packet_in.lon = 963497880;
    packet_in.alt = 963498088;
    packet_in.frame = 161;
    packet_in.command_id = 18171;

    mavlink::voice_control::msg::VOICE_WAYPOINT packet1{};
    mavlink::voice_control::msg::VOICE_WAYPOINT packet2{};

    packet1 = packet_in;

    //std::cout << packet1.to_yaml() << std::endl;

    packet1.serialize(map1);

    mavlink::mavlink_finalize_message(&msg, 1, 1, packet1.MIN_LENGTH, packet1.LENGTH, packet1.CRC_EXTRA);

    packet2.deserialize(map2);

    EXPECT_EQ(packet1.timestamp_ms, packet2.timestamp_ms);
    EXPECT_EQ(packet1.seq, packet2.seq);
    EXPECT_EQ(packet1.label, packet2.label);
    EXPECT_EQ(packet1.lat, packet2.lat);
    EXPECT_EQ(packet1.lon, packet2.lon);
    EXPECT_EQ(packet1.alt, packet2.alt);
    EXPECT_EQ(packet1.frame, packet2.frame);
    EXPECT_EQ(packet1.command_id, packet2.command_id);
}

#ifdef TEST_INTEROP
TEST(voice_control_interop, VOICE_WAYPOINT)
{
    mavlink_message_t msg;

    // to get nice print
    memset(&msg, 0, sizeof(msg));

    mavlink_voice_waypoint_t packet_c {
         963497464, 963497672, 963497880, 963498088, 18067, 18171, "UVWXYZABCDEFGHIJKLMNOPQRSTUVWXY", 161
    };

    mavlink::voice_control::msg::VOICE_WAYPOINT packet_in{};
    packet_in.timestamp_ms = 963497464;
    packet_in.seq = 18067;
    packet_in.label = to_char_array("UVWXYZABCDEFGHIJKLMNOPQRSTUVWXY");
    packet_in.lat = 963497672;
    packet_in.lon = 963497880;
    packet_in.alt = 963498088;
    packet_in.frame = 161;
    packet_in.command_id = 18171;

    mavlink::voice_control::msg::VOICE_WAYPOINT packet2{};

    mavlink_msg_voice_waypoint_encode(1, 1, &msg, &packet_c);

    // simulate message-handling callback
    [&packet2](const mavlink_message_t *cmsg) {
        MsgMap map2(cmsg);

        packet2.deserialize(map2);
    } (&msg);

    EXPECT_EQ(packet_in.timestamp_ms, packet2.timestamp_ms);
    EXPECT_EQ(packet_in.seq, packet2.seq);
    EXPECT_EQ(packet_in.label, packet2.label);
    EXPECT_EQ(packet_in.lat, packet2.lat);
    EXPECT_EQ(packet_in.lon, packet2.lon);
    EXPECT_EQ(packet_in.alt, packet2.alt);
    EXPECT_EQ(packet_in.frame, packet2.frame);
    EXPECT_EQ(packet_in.command_id, packet2.command_id);

#ifdef PRINT_MSG
    PRINT_MSG(msg);
#endif
}
#endif

TEST(voice_control, VOICE_EMERGENCY)
{
    mavlink::mavlink_message_t msg;
    mavlink::MsgMap map1(msg);
    mavlink::MsgMap map2(msg);

    mavlink::voice_control::msg::VOICE_EMERGENCY packet_in{};
    packet_in.timestamp_ms = 963497464;
    packet_in.emergency_type = to_char_array("IJKLMNOPQRSTUVW");
    packet_in.confidence = 45.0;
    packet_in.source = 77;

    mavlink::voice_control::msg::VOICE_EMERGENCY packet1{};
    mavlink::voice_control::msg::VOICE_EMERGENCY packet2{};

    packet1 = packet_in;

    //std::cout << packet1.to_yaml() << std::endl;

    packet1.serialize(map1);

    mavlink::mavlink_finalize_message(&msg, 1, 1, packet1.MIN_LENGTH, packet1.LENGTH, packet1.CRC_EXTRA);

    packet2.deserialize(map2);

    EXPECT_EQ(packet1.timestamp_ms, packet2.timestamp_ms);
    EXPECT_EQ(packet1.emergency_type, packet2.emergency_type);
    EXPECT_EQ(packet1.confidence, packet2.confidence);
    EXPECT_EQ(packet1.source, packet2.source);
}

#ifdef TEST_INTEROP
TEST(voice_control_interop, VOICE_EMERGENCY)
{
    mavlink_message_t msg;

    // to get nice print
    memset(&msg, 0, sizeof(msg));

    mavlink_voice_emergency_t packet_c {
         963497464, 45.0, "IJKLMNOPQRSTUVW", 77
    };

    mavlink::voice_control::msg::VOICE_EMERGENCY packet_in{};
    packet_in.timestamp_ms = 963497464;
    packet_in.emergency_type = to_char_array("IJKLMNOPQRSTUVW");
    packet_in.confidence = 45.0;
    packet_in.source = 77;

    mavlink::voice_control::msg::VOICE_EMERGENCY packet2{};

    mavlink_msg_voice_emergency_encode(1, 1, &msg, &packet_c);

    // simulate message-handling callback
    [&packet2](const mavlink_message_t *cmsg) {
        MsgMap map2(cmsg);

        packet2.deserialize(map2);
    } (&msg);

    EXPECT_EQ(packet_in.timestamp_ms, packet2.timestamp_ms);
    EXPECT_EQ(packet_in.emergency_type, packet2.emergency_type);
    EXPECT_EQ(packet_in.confidence, packet2.confidence);
    EXPECT_EQ(packet_in.source, packet2.source);

#ifdef PRINT_MSG
    PRINT_MSG(msg);
#endif
}
#endif

TEST(voice_control, SILVUS_LINK_STATUS)
{
    mavlink::mavlink_message_t msg;
    mavlink::MsgMap map1(msg);
    mavlink::MsgMap map2(msg);

    mavlink::voice_control::msg::SILVUS_LINK_STATUS packet_in{};
    packet_in.timestamp_ms = 963497464;
    packet_in.radio_id = 181;
    packet_in.neighbor_count = 248;
    packet_in.snr_db_array = {{ 45.0, 46.0, 47.0, 48.0, 49.0, 50.0, 51.0, 52.0 }};
    packet_in.per_array = {{ 269.0, 270.0, 271.0, 272.0, 273.0, 274.0, 275.0, 276.0 }};
    packet_in.rssi_dbm_array = {{ 493.0, 494.0, 495.0, 496.0, 497.0, 498.0, 499.0, 500.0 }};
    packet_in.etx_array = {{ 23059, 23060, 23061, 23062, 23063, 23064, 23065, 23066 }};
    packet_in.hop_count_array = {{ 59, 60, 61, 62, 63, 64, 65, 66 }};
    packet_in.channel_mhz_array = {{ 23891, 23892, 23893, 23894, 23895, 23896, 23897, 23898 }};
    packet_in.cpu_usage = 717.0;
    packet_in.temperature_c = 745.0;
    packet_in.uptime_sec = 963503080;

    mavlink::voice_control::msg::SILVUS_LINK_STATUS packet1{};
    mavlink::voice_control::msg::SILVUS_LINK_STATUS packet2{};

    packet1 = packet_in;

    //std::cout << packet1.to_yaml() << std::endl;

    packet1.serialize(map1);

    mavlink::mavlink_finalize_message(&msg, 1, 1, packet1.MIN_LENGTH, packet1.LENGTH, packet1.CRC_EXTRA);

    packet2.deserialize(map2);

    EXPECT_EQ(packet1.timestamp_ms, packet2.timestamp_ms);
    EXPECT_EQ(packet1.radio_id, packet2.radio_id);
    EXPECT_EQ(packet1.neighbor_count, packet2.neighbor_count);
    EXPECT_EQ(packet1.snr_db_array, packet2.snr_db_array);
    EXPECT_EQ(packet1.per_array, packet2.per_array);
    EXPECT_EQ(packet1.rssi_dbm_array, packet2.rssi_dbm_array);
    EXPECT_EQ(packet1.etx_array, packet2.etx_array);
    EXPECT_EQ(packet1.hop_count_array, packet2.hop_count_array);
    EXPECT_EQ(packet1.channel_mhz_array, packet2.channel_mhz_array);
    EXPECT_EQ(packet1.cpu_usage, packet2.cpu_usage);
    EXPECT_EQ(packet1.temperature_c, packet2.temperature_c);
    EXPECT_EQ(packet1.uptime_sec, packet2.uptime_sec);
}

#ifdef TEST_INTEROP
TEST(voice_control_interop, SILVUS_LINK_STATUS)
{
    mavlink_message_t msg;

    // to get nice print
    memset(&msg, 0, sizeof(msg));

    mavlink_silvus_link_status_t packet_c {
         963497464, { 45.0, 46.0, 47.0, 48.0, 49.0, 50.0, 51.0, 52.0 }, { 269.0, 270.0, 271.0, 272.0, 273.0, 274.0, 275.0, 276.0 }, { 493.0, 494.0, 495.0, 496.0, 497.0, 498.0, 499.0, 500.0 }, 717.0, 745.0, 963503080, { 23059, 23060, 23061, 23062, 23063, 23064, 23065, 23066 }, { 23891, 23892, 23893, 23894, 23895, 23896, 23897, 23898 }, 181, 248, { 59, 60, 61, 62, 63, 64, 65, 66 }
    };

    mavlink::voice_control::msg::SILVUS_LINK_STATUS packet_in{};
    packet_in.timestamp_ms = 963497464;
    packet_in.radio_id = 181;
    packet_in.neighbor_count = 248;
    packet_in.snr_db_array = {{ 45.0, 46.0, 47.0, 48.0, 49.0, 50.0, 51.0, 52.0 }};
    packet_in.per_array = {{ 269.0, 270.0, 271.0, 272.0, 273.0, 274.0, 275.0, 276.0 }};
    packet_in.rssi_dbm_array = {{ 493.0, 494.0, 495.0, 496.0, 497.0, 498.0, 499.0, 500.0 }};
    packet_in.etx_array = {{ 23059, 23060, 23061, 23062, 23063, 23064, 23065, 23066 }};
    packet_in.hop_count_array = {{ 59, 60, 61, 62, 63, 64, 65, 66 }};
    packet_in.channel_mhz_array = {{ 23891, 23892, 23893, 23894, 23895, 23896, 23897, 23898 }};
    packet_in.cpu_usage = 717.0;
    packet_in.temperature_c = 745.0;
    packet_in.uptime_sec = 963503080;

    mavlink::voice_control::msg::SILVUS_LINK_STATUS packet2{};

    mavlink_msg_silvus_link_status_encode(1, 1, &msg, &packet_c);

    // simulate message-handling callback
    [&packet2](const mavlink_message_t *cmsg) {
        MsgMap map2(cmsg);

        packet2.deserialize(map2);
    } (&msg);

    EXPECT_EQ(packet_in.timestamp_ms, packet2.timestamp_ms);
    EXPECT_EQ(packet_in.radio_id, packet2.radio_id);
    EXPECT_EQ(packet_in.neighbor_count, packet2.neighbor_count);
    EXPECT_EQ(packet_in.snr_db_array, packet2.snr_db_array);
    EXPECT_EQ(packet_in.per_array, packet2.per_array);
    EXPECT_EQ(packet_in.rssi_dbm_array, packet2.rssi_dbm_array);
    EXPECT_EQ(packet_in.etx_array, packet2.etx_array);
    EXPECT_EQ(packet_in.hop_count_array, packet2.hop_count_array);
    EXPECT_EQ(packet_in.channel_mhz_array, packet2.channel_mhz_array);
    EXPECT_EQ(packet_in.cpu_usage, packet2.cpu_usage);
    EXPECT_EQ(packet_in.temperature_c, packet2.temperature_c);
    EXPECT_EQ(packet_in.uptime_sec, packet2.uptime_sec);

#ifdef PRINT_MSG
    PRINT_MSG(msg);
#endif
}
#endif

TEST(voice_control, SILVUS_REOPT_STATUS)
{
    mavlink::mavlink_message_t msg;
    mavlink::MsgMap map1(msg);
    mavlink::MsgMap map2(msg);

    mavlink::voice_control::msg::SILVUS_REOPT_STATUS packet_in{};
    packet_in.timestamp_ms = 963497464;
    packet_in.cycle_id = 18067;
    packet_in.status = 27;
    packet_in.trigger_type = 94;
    packet_in.trigger_source_id = 161;
    packet_in.prev_objective = 45.0;
    packet_in.new_objective = 73.0;
    packet_in.solve_time_ms = 963498088;
    packet_in.freq_changes_count = 228;
    packet_in.old_freq_mhz = {{ 18171, 18172, 18173, 18174, 18175, 18176, 18177, 18178 }};
    packet_in.new_freq_mhz = {{ 19003, 19004, 19005, 19006, 19007, 19008, 19009, 19010 }};

    mavlink::voice_control::msg::SILVUS_REOPT_STATUS packet1{};
    mavlink::voice_control::msg::SILVUS_REOPT_STATUS packet2{};

    packet1 = packet_in;

    //std::cout << packet1.to_yaml() << std::endl;

    packet1.serialize(map1);

    mavlink::mavlink_finalize_message(&msg, 1, 1, packet1.MIN_LENGTH, packet1.LENGTH, packet1.CRC_EXTRA);

    packet2.deserialize(map2);

    EXPECT_EQ(packet1.timestamp_ms, packet2.timestamp_ms);
    EXPECT_EQ(packet1.cycle_id, packet2.cycle_id);
    EXPECT_EQ(packet1.status, packet2.status);
    EXPECT_EQ(packet1.trigger_type, packet2.trigger_type);
    EXPECT_EQ(packet1.trigger_source_id, packet2.trigger_source_id);
    EXPECT_EQ(packet1.prev_objective, packet2.prev_objective);
    EXPECT_EQ(packet1.new_objective, packet2.new_objective);
    EXPECT_EQ(packet1.solve_time_ms, packet2.solve_time_ms);
    EXPECT_EQ(packet1.freq_changes_count, packet2.freq_changes_count);
    EXPECT_EQ(packet1.old_freq_mhz, packet2.old_freq_mhz);
    EXPECT_EQ(packet1.new_freq_mhz, packet2.new_freq_mhz);
}

#ifdef TEST_INTEROP
TEST(voice_control_interop, SILVUS_REOPT_STATUS)
{
    mavlink_message_t msg;

    // to get nice print
    memset(&msg, 0, sizeof(msg));

    mavlink_silvus_reopt_status_t packet_c {
         963497464, 45.0, 73.0, 963498088, 18067, { 18171, 18172, 18173, 18174, 18175, 18176, 18177, 18178 }, { 19003, 19004, 19005, 19006, 19007, 19008, 19009, 19010 }, 27, 94, 161, 228
    };

    mavlink::voice_control::msg::SILVUS_REOPT_STATUS packet_in{};
    packet_in.timestamp_ms = 963497464;
    packet_in.cycle_id = 18067;
    packet_in.status = 27;
    packet_in.trigger_type = 94;
    packet_in.trigger_source_id = 161;
    packet_in.prev_objective = 45.0;
    packet_in.new_objective = 73.0;
    packet_in.solve_time_ms = 963498088;
    packet_in.freq_changes_count = 228;
    packet_in.old_freq_mhz = {{ 18171, 18172, 18173, 18174, 18175, 18176, 18177, 18178 }};
    packet_in.new_freq_mhz = {{ 19003, 19004, 19005, 19006, 19007, 19008, 19009, 19010 }};

    mavlink::voice_control::msg::SILVUS_REOPT_STATUS packet2{};

    mavlink_msg_silvus_reopt_status_encode(1, 1, &msg, &packet_c);

    // simulate message-handling callback
    [&packet2](const mavlink_message_t *cmsg) {
        MsgMap map2(cmsg);

        packet2.deserialize(map2);
    } (&msg);

    EXPECT_EQ(packet_in.timestamp_ms, packet2.timestamp_ms);
    EXPECT_EQ(packet_in.cycle_id, packet2.cycle_id);
    EXPECT_EQ(packet_in.status, packet2.status);
    EXPECT_EQ(packet_in.trigger_type, packet2.trigger_type);
    EXPECT_EQ(packet_in.trigger_source_id, packet2.trigger_source_id);
    EXPECT_EQ(packet_in.prev_objective, packet2.prev_objective);
    EXPECT_EQ(packet_in.new_objective, packet2.new_objective);
    EXPECT_EQ(packet_in.solve_time_ms, packet2.solve_time_ms);
    EXPECT_EQ(packet_in.freq_changes_count, packet2.freq_changes_count);
    EXPECT_EQ(packet_in.old_freq_mhz, packet2.old_freq_mhz);
    EXPECT_EQ(packet_in.new_freq_mhz, packet2.new_freq_mhz);

#ifdef PRINT_MSG
    PRINT_MSG(msg);
#endif
}
#endif

TEST(voice_control, SILVUS_CHANNEL_CMD)
{
    mavlink::mavlink_message_t msg;
    mavlink::MsgMap map1(msg);
    mavlink::MsgMap map2(msg);

    mavlink::voice_control::msg::SILVUS_CHANNEL_CMD packet_in{};
    packet_in.timestamp_ms = 963497464;
    packet_in.target_radio_id = 175;
    packet_in.channel_mhz = 17859;
    packet_in.bandwidth_mhz = 242;
    packet_in.tx_power_dbm = 53;
    packet_in.priority = 120;
    packet_in.valid_from_ms = 963497672;
    packet_in.valid_until_ms = 963497880;

    mavlink::voice_control::msg::SILVUS_CHANNEL_CMD packet1{};
    mavlink::voice_control::msg::SILVUS_CHANNEL_CMD packet2{};

    packet1 = packet_in;

    //std::cout << packet1.to_yaml() << std::endl;

    packet1.serialize(map1);

    mavlink::mavlink_finalize_message(&msg, 1, 1, packet1.MIN_LENGTH, packet1.LENGTH, packet1.CRC_EXTRA);

    packet2.deserialize(map2);

    EXPECT_EQ(packet1.timestamp_ms, packet2.timestamp_ms);
    EXPECT_EQ(packet1.target_radio_id, packet2.target_radio_id);
    EXPECT_EQ(packet1.channel_mhz, packet2.channel_mhz);
    EXPECT_EQ(packet1.bandwidth_mhz, packet2.bandwidth_mhz);
    EXPECT_EQ(packet1.tx_power_dbm, packet2.tx_power_dbm);
    EXPECT_EQ(packet1.priority, packet2.priority);
    EXPECT_EQ(packet1.valid_from_ms, packet2.valid_from_ms);
    EXPECT_EQ(packet1.valid_until_ms, packet2.valid_until_ms);
}

#ifdef TEST_INTEROP
TEST(voice_control_interop, SILVUS_CHANNEL_CMD)
{
    mavlink_message_t msg;

    // to get nice print
    memset(&msg, 0, sizeof(msg));

    mavlink_silvus_channel_cmd_t packet_c {
         963497464, 963497672, 963497880, 17859, 175, 242, 53, 120
    };

    mavlink::voice_control::msg::SILVUS_CHANNEL_CMD packet_in{};
    packet_in.timestamp_ms = 963497464;
    packet_in.target_radio_id = 175;
    packet_in.channel_mhz = 17859;
    packet_in.bandwidth_mhz = 242;
    packet_in.tx_power_dbm = 53;
    packet_in.priority = 120;
    packet_in.valid_from_ms = 963497672;
    packet_in.valid_until_ms = 963497880;

    mavlink::voice_control::msg::SILVUS_CHANNEL_CMD packet2{};

    mavlink_msg_silvus_channel_cmd_encode(1, 1, &msg, &packet_c);

    // simulate message-handling callback
    [&packet2](const mavlink_message_t *cmsg) {
        MsgMap map2(cmsg);

        packet2.deserialize(map2);
    } (&msg);

    EXPECT_EQ(packet_in.timestamp_ms, packet2.timestamp_ms);
    EXPECT_EQ(packet_in.target_radio_id, packet2.target_radio_id);
    EXPECT_EQ(packet_in.channel_mhz, packet2.channel_mhz);
    EXPECT_EQ(packet_in.bandwidth_mhz, packet2.bandwidth_mhz);
    EXPECT_EQ(packet_in.tx_power_dbm, packet2.tx_power_dbm);
    EXPECT_EQ(packet_in.priority, packet2.priority);
    EXPECT_EQ(packet_in.valid_from_ms, packet2.valid_from_ms);
    EXPECT_EQ(packet_in.valid_until_ms, packet2.valid_until_ms);

#ifdef PRINT_MSG
    PRINT_MSG(msg);
#endif
}
#endif
