#pragma once
// MESSAGE SILVUS_REOPT_STATUS PACKING

#include <stdint.h>

#define MAVLINK_MSG_ID_SILVUS_REOPT_STATUS 30011


typedef struct __mavlink_silvus_reopt_status_t {
 uint32_t timestamp_ms; /*<  Timestamp in milliseconds since boot*/
 float prev_objective; /*<  Previous objective value*/
 float new_objective; /*<  New objective value*/
 uint32_t solve_time_ms; /*<  Solve time in milliseconds*/
 uint16_t cycle_id; /*<  Reoptimization cycle ID*/
 uint16_t old_freq_mhz[8]; /*<  Old frequencies (MHz)*/
 uint16_t new_freq_mhz[8]; /*<  New frequencies (MHz)*/
 uint8_t status; /*<  0=SUCCESS, 1=ROLLED_BACK, 2=DEGRADED, 3=FAILED*/
 uint8_t trigger_type; /*<  0=PER_HIGH, 1=SNR_LOW, 2=ETX_HIGH, 3=HOP_INCREASE, 4=LINK_LOST, 5=MANUAL, 6=PERIODIC*/
 uint8_t trigger_source_id; /*<  Trigger source radio ID*/
 uint8_t freq_changes_count; /*<  Number of frequency changes*/
} mavlink_silvus_reopt_status_t;

#define MAVLINK_MSG_ID_SILVUS_REOPT_STATUS_LEN 54
#define MAVLINK_MSG_ID_SILVUS_REOPT_STATUS_MIN_LEN 54
#define MAVLINK_MSG_ID_30011_LEN 54
#define MAVLINK_MSG_ID_30011_MIN_LEN 54

#define MAVLINK_MSG_ID_SILVUS_REOPT_STATUS_CRC 107
#define MAVLINK_MSG_ID_30011_CRC 107

#define MAVLINK_MSG_SILVUS_REOPT_STATUS_FIELD_OLD_FREQ_MHZ_LEN 8
#define MAVLINK_MSG_SILVUS_REOPT_STATUS_FIELD_NEW_FREQ_MHZ_LEN 8

#if MAVLINK_COMMAND_24BIT
#define MAVLINK_MESSAGE_INFO_SILVUS_REOPT_STATUS { \
    30011, \
    "SILVUS_REOPT_STATUS", \
    11, \
    {  { "timestamp_ms", NULL, MAVLINK_TYPE_UINT32_T, 0, 0, offsetof(mavlink_silvus_reopt_status_t, timestamp_ms) }, \
         { "cycle_id", NULL, MAVLINK_TYPE_UINT16_T, 0, 16, offsetof(mavlink_silvus_reopt_status_t, cycle_id) }, \
         { "status", NULL, MAVLINK_TYPE_UINT8_T, 0, 50, offsetof(mavlink_silvus_reopt_status_t, status) }, \
         { "trigger_type", NULL, MAVLINK_TYPE_UINT8_T, 0, 51, offsetof(mavlink_silvus_reopt_status_t, trigger_type) }, \
         { "trigger_source_id", NULL, MAVLINK_TYPE_UINT8_T, 0, 52, offsetof(mavlink_silvus_reopt_status_t, trigger_source_id) }, \
         { "prev_objective", NULL, MAVLINK_TYPE_FLOAT, 0, 4, offsetof(mavlink_silvus_reopt_status_t, prev_objective) }, \
         { "new_objective", NULL, MAVLINK_TYPE_FLOAT, 0, 8, offsetof(mavlink_silvus_reopt_status_t, new_objective) }, \
         { "solve_time_ms", NULL, MAVLINK_TYPE_UINT32_T, 0, 12, offsetof(mavlink_silvus_reopt_status_t, solve_time_ms) }, \
         { "freq_changes_count", NULL, MAVLINK_TYPE_UINT8_T, 0, 53, offsetof(mavlink_silvus_reopt_status_t, freq_changes_count) }, \
         { "old_freq_mhz", NULL, MAVLINK_TYPE_UINT16_T, 8, 18, offsetof(mavlink_silvus_reopt_status_t, old_freq_mhz) }, \
         { "new_freq_mhz", NULL, MAVLINK_TYPE_UINT16_T, 8, 34, offsetof(mavlink_silvus_reopt_status_t, new_freq_mhz) }, \
         } \
}
#else
#define MAVLINK_MESSAGE_INFO_SILVUS_REOPT_STATUS { \
    "SILVUS_REOPT_STATUS", \
    11, \
    {  { "timestamp_ms", NULL, MAVLINK_TYPE_UINT32_T, 0, 0, offsetof(mavlink_silvus_reopt_status_t, timestamp_ms) }, \
         { "cycle_id", NULL, MAVLINK_TYPE_UINT16_T, 0, 16, offsetof(mavlink_silvus_reopt_status_t, cycle_id) }, \
         { "status", NULL, MAVLINK_TYPE_UINT8_T, 0, 50, offsetof(mavlink_silvus_reopt_status_t, status) }, \
         { "trigger_type", NULL, MAVLINK_TYPE_UINT8_T, 0, 51, offsetof(mavlink_silvus_reopt_status_t, trigger_type) }, \
         { "trigger_source_id", NULL, MAVLINK_TYPE_UINT8_T, 0, 52, offsetof(mavlink_silvus_reopt_status_t, trigger_source_id) }, \
         { "prev_objective", NULL, MAVLINK_TYPE_FLOAT, 0, 4, offsetof(mavlink_silvus_reopt_status_t, prev_objective) }, \
         { "new_objective", NULL, MAVLINK_TYPE_FLOAT, 0, 8, offsetof(mavlink_silvus_reopt_status_t, new_objective) }, \
         { "solve_time_ms", NULL, MAVLINK_TYPE_UINT32_T, 0, 12, offsetof(mavlink_silvus_reopt_status_t, solve_time_ms) }, \
         { "freq_changes_count", NULL, MAVLINK_TYPE_UINT8_T, 0, 53, offsetof(mavlink_silvus_reopt_status_t, freq_changes_count) }, \
         { "old_freq_mhz", NULL, MAVLINK_TYPE_UINT16_T, 8, 18, offsetof(mavlink_silvus_reopt_status_t, old_freq_mhz) }, \
         { "new_freq_mhz", NULL, MAVLINK_TYPE_UINT16_T, 8, 34, offsetof(mavlink_silvus_reopt_status_t, new_freq_mhz) }, \
         } \
}
#endif

/**
 * @brief Pack a silvus_reopt_status message
 * @param system_id ID of this system
 * @param component_id ID of this component (e.g. 200 for IMU)
 * @param msg The MAVLink message to compress the data into
 *
 * @param timestamp_ms  Timestamp in milliseconds since boot
 * @param cycle_id  Reoptimization cycle ID
 * @param status  0=SUCCESS, 1=ROLLED_BACK, 2=DEGRADED, 3=FAILED
 * @param trigger_type  0=PER_HIGH, 1=SNR_LOW, 2=ETX_HIGH, 3=HOP_INCREASE, 4=LINK_LOST, 5=MANUAL, 6=PERIODIC
 * @param trigger_source_id  Trigger source radio ID
 * @param prev_objective  Previous objective value
 * @param new_objective  New objective value
 * @param solve_time_ms  Solve time in milliseconds
 * @param freq_changes_count  Number of frequency changes
 * @param old_freq_mhz  Old frequencies (MHz)
 * @param new_freq_mhz  New frequencies (MHz)
 * @return length of the message in bytes (excluding serial stream start sign)
 */
static inline uint16_t mavlink_msg_silvus_reopt_status_pack(uint8_t system_id, uint8_t component_id, mavlink_message_t* msg,
                               uint32_t timestamp_ms, uint16_t cycle_id, uint8_t status, uint8_t trigger_type, uint8_t trigger_source_id, float prev_objective, float new_objective, uint32_t solve_time_ms, uint8_t freq_changes_count, const uint16_t *old_freq_mhz, const uint16_t *new_freq_mhz)
{
#if MAVLINK_NEED_BYTE_SWAP || !MAVLINK_ALIGNED_FIELDS
    char buf[MAVLINK_MSG_ID_SILVUS_REOPT_STATUS_LEN];
    _mav_put_uint32_t(buf, 0, timestamp_ms);
    _mav_put_float(buf, 4, prev_objective);
    _mav_put_float(buf, 8, new_objective);
    _mav_put_uint32_t(buf, 12, solve_time_ms);
    _mav_put_uint16_t(buf, 16, cycle_id);
    _mav_put_uint8_t(buf, 50, status);
    _mav_put_uint8_t(buf, 51, trigger_type);
    _mav_put_uint8_t(buf, 52, trigger_source_id);
    _mav_put_uint8_t(buf, 53, freq_changes_count);
    _mav_put_uint16_t_array(buf, 18, old_freq_mhz, 8);
    _mav_put_uint16_t_array(buf, 34, new_freq_mhz, 8);
        memcpy(_MAV_PAYLOAD_NON_CONST(msg), buf, MAVLINK_MSG_ID_SILVUS_REOPT_STATUS_LEN);
#else
    mavlink_silvus_reopt_status_t packet;
    packet.timestamp_ms = timestamp_ms;
    packet.prev_objective = prev_objective;
    packet.new_objective = new_objective;
    packet.solve_time_ms = solve_time_ms;
    packet.cycle_id = cycle_id;
    packet.status = status;
    packet.trigger_type = trigger_type;
    packet.trigger_source_id = trigger_source_id;
    packet.freq_changes_count = freq_changes_count;
    mav_array_memcpy(packet.old_freq_mhz, old_freq_mhz, sizeof(uint16_t)*8);
    mav_array_memcpy(packet.new_freq_mhz, new_freq_mhz, sizeof(uint16_t)*8);
        memcpy(_MAV_PAYLOAD_NON_CONST(msg), &packet, MAVLINK_MSG_ID_SILVUS_REOPT_STATUS_LEN);
#endif

    msg->msgid = MAVLINK_MSG_ID_SILVUS_REOPT_STATUS;
    return mavlink_finalize_message(msg, system_id, component_id, MAVLINK_MSG_ID_SILVUS_REOPT_STATUS_MIN_LEN, MAVLINK_MSG_ID_SILVUS_REOPT_STATUS_LEN, MAVLINK_MSG_ID_SILVUS_REOPT_STATUS_CRC);
}

/**
 * @brief Pack a silvus_reopt_status message
 * @param system_id ID of this system
 * @param component_id ID of this component (e.g. 200 for IMU)
 * @param status MAVLink status structure
 * @param msg The MAVLink message to compress the data into
 *
 * @param timestamp_ms  Timestamp in milliseconds since boot
 * @param cycle_id  Reoptimization cycle ID
 * @param status  0=SUCCESS, 1=ROLLED_BACK, 2=DEGRADED, 3=FAILED
 * @param trigger_type  0=PER_HIGH, 1=SNR_LOW, 2=ETX_HIGH, 3=HOP_INCREASE, 4=LINK_LOST, 5=MANUAL, 6=PERIODIC
 * @param trigger_source_id  Trigger source radio ID
 * @param prev_objective  Previous objective value
 * @param new_objective  New objective value
 * @param solve_time_ms  Solve time in milliseconds
 * @param freq_changes_count  Number of frequency changes
 * @param old_freq_mhz  Old frequencies (MHz)
 * @param new_freq_mhz  New frequencies (MHz)
 * @return length of the message in bytes (excluding serial stream start sign)
 */
static inline uint16_t mavlink_msg_silvus_reopt_status_pack_status(uint8_t system_id, uint8_t component_id, mavlink_status_t *_status, mavlink_message_t* msg,
                               uint32_t timestamp_ms, uint16_t cycle_id, uint8_t status, uint8_t trigger_type, uint8_t trigger_source_id, float prev_objective, float new_objective, uint32_t solve_time_ms, uint8_t freq_changes_count, const uint16_t *old_freq_mhz, const uint16_t *new_freq_mhz)
{
#if MAVLINK_NEED_BYTE_SWAP || !MAVLINK_ALIGNED_FIELDS
    char buf[MAVLINK_MSG_ID_SILVUS_REOPT_STATUS_LEN];
    _mav_put_uint32_t(buf, 0, timestamp_ms);
    _mav_put_float(buf, 4, prev_objective);
    _mav_put_float(buf, 8, new_objective);
    _mav_put_uint32_t(buf, 12, solve_time_ms);
    _mav_put_uint16_t(buf, 16, cycle_id);
    _mav_put_uint8_t(buf, 50, status);
    _mav_put_uint8_t(buf, 51, trigger_type);
    _mav_put_uint8_t(buf, 52, trigger_source_id);
    _mav_put_uint8_t(buf, 53, freq_changes_count);
    _mav_put_uint16_t_array(buf, 18, old_freq_mhz, 8);
    _mav_put_uint16_t_array(buf, 34, new_freq_mhz, 8);
        memcpy(_MAV_PAYLOAD_NON_CONST(msg), buf, MAVLINK_MSG_ID_SILVUS_REOPT_STATUS_LEN);
#else
    mavlink_silvus_reopt_status_t packet;
    packet.timestamp_ms = timestamp_ms;
    packet.prev_objective = prev_objective;
    packet.new_objective = new_objective;
    packet.solve_time_ms = solve_time_ms;
    packet.cycle_id = cycle_id;
    packet.status = status;
    packet.trigger_type = trigger_type;
    packet.trigger_source_id = trigger_source_id;
    packet.freq_changes_count = freq_changes_count;
    mav_array_memcpy(packet.old_freq_mhz, old_freq_mhz, sizeof(uint16_t)*8);
    mav_array_memcpy(packet.new_freq_mhz, new_freq_mhz, sizeof(uint16_t)*8);
        memcpy(_MAV_PAYLOAD_NON_CONST(msg), &packet, MAVLINK_MSG_ID_SILVUS_REOPT_STATUS_LEN);
#endif

    msg->msgid = MAVLINK_MSG_ID_SILVUS_REOPT_STATUS;
#if MAVLINK_CRC_EXTRA
    return mavlink_finalize_message_buffer(msg, system_id, component_id, _status, MAVLINK_MSG_ID_SILVUS_REOPT_STATUS_MIN_LEN, MAVLINK_MSG_ID_SILVUS_REOPT_STATUS_LEN, MAVLINK_MSG_ID_SILVUS_REOPT_STATUS_CRC);
#else
    return mavlink_finalize_message_buffer(msg, system_id, component_id, _status, MAVLINK_MSG_ID_SILVUS_REOPT_STATUS_MIN_LEN, MAVLINK_MSG_ID_SILVUS_REOPT_STATUS_LEN);
#endif
}

/**
 * @brief Pack a silvus_reopt_status message on a channel
 * @param system_id ID of this system
 * @param component_id ID of this component (e.g. 200 for IMU)
 * @param chan The MAVLink channel this message will be sent over
 * @param msg The MAVLink message to compress the data into
 * @param timestamp_ms  Timestamp in milliseconds since boot
 * @param cycle_id  Reoptimization cycle ID
 * @param status  0=SUCCESS, 1=ROLLED_BACK, 2=DEGRADED, 3=FAILED
 * @param trigger_type  0=PER_HIGH, 1=SNR_LOW, 2=ETX_HIGH, 3=HOP_INCREASE, 4=LINK_LOST, 5=MANUAL, 6=PERIODIC
 * @param trigger_source_id  Trigger source radio ID
 * @param prev_objective  Previous objective value
 * @param new_objective  New objective value
 * @param solve_time_ms  Solve time in milliseconds
 * @param freq_changes_count  Number of frequency changes
 * @param old_freq_mhz  Old frequencies (MHz)
 * @param new_freq_mhz  New frequencies (MHz)
 * @return length of the message in bytes (excluding serial stream start sign)
 */
static inline uint16_t mavlink_msg_silvus_reopt_status_pack_chan(uint8_t system_id, uint8_t component_id, uint8_t chan,
                               mavlink_message_t* msg,
                                   uint32_t timestamp_ms,uint16_t cycle_id,uint8_t status,uint8_t trigger_type,uint8_t trigger_source_id,float prev_objective,float new_objective,uint32_t solve_time_ms,uint8_t freq_changes_count,const uint16_t *old_freq_mhz,const uint16_t *new_freq_mhz)
{
#if MAVLINK_NEED_BYTE_SWAP || !MAVLINK_ALIGNED_FIELDS
    char buf[MAVLINK_MSG_ID_SILVUS_REOPT_STATUS_LEN];
    _mav_put_uint32_t(buf, 0, timestamp_ms);
    _mav_put_float(buf, 4, prev_objective);
    _mav_put_float(buf, 8, new_objective);
    _mav_put_uint32_t(buf, 12, solve_time_ms);
    _mav_put_uint16_t(buf, 16, cycle_id);
    _mav_put_uint8_t(buf, 50, status);
    _mav_put_uint8_t(buf, 51, trigger_type);
    _mav_put_uint8_t(buf, 52, trigger_source_id);
    _mav_put_uint8_t(buf, 53, freq_changes_count);
    _mav_put_uint16_t_array(buf, 18, old_freq_mhz, 8);
    _mav_put_uint16_t_array(buf, 34, new_freq_mhz, 8);
        memcpy(_MAV_PAYLOAD_NON_CONST(msg), buf, MAVLINK_MSG_ID_SILVUS_REOPT_STATUS_LEN);
#else
    mavlink_silvus_reopt_status_t packet;
    packet.timestamp_ms = timestamp_ms;
    packet.prev_objective = prev_objective;
    packet.new_objective = new_objective;
    packet.solve_time_ms = solve_time_ms;
    packet.cycle_id = cycle_id;
    packet.status = status;
    packet.trigger_type = trigger_type;
    packet.trigger_source_id = trigger_source_id;
    packet.freq_changes_count = freq_changes_count;
    mav_array_memcpy(packet.old_freq_mhz, old_freq_mhz, sizeof(uint16_t)*8);
    mav_array_memcpy(packet.new_freq_mhz, new_freq_mhz, sizeof(uint16_t)*8);
        memcpy(_MAV_PAYLOAD_NON_CONST(msg), &packet, MAVLINK_MSG_ID_SILVUS_REOPT_STATUS_LEN);
#endif

    msg->msgid = MAVLINK_MSG_ID_SILVUS_REOPT_STATUS;
    return mavlink_finalize_message_chan(msg, system_id, component_id, chan, MAVLINK_MSG_ID_SILVUS_REOPT_STATUS_MIN_LEN, MAVLINK_MSG_ID_SILVUS_REOPT_STATUS_LEN, MAVLINK_MSG_ID_SILVUS_REOPT_STATUS_CRC);
}

/**
 * @brief Encode a silvus_reopt_status struct
 *
 * @param system_id ID of this system
 * @param component_id ID of this component (e.g. 200 for IMU)
 * @param msg The MAVLink message to compress the data into
 * @param silvus_reopt_status C-struct to read the message contents from
 */
static inline uint16_t mavlink_msg_silvus_reopt_status_encode(uint8_t system_id, uint8_t component_id, mavlink_message_t* msg, const mavlink_silvus_reopt_status_t* silvus_reopt_status)
{
    return mavlink_msg_silvus_reopt_status_pack(system_id, component_id, msg, silvus_reopt_status->timestamp_ms, silvus_reopt_status->cycle_id, silvus_reopt_status->status, silvus_reopt_status->trigger_type, silvus_reopt_status->trigger_source_id, silvus_reopt_status->prev_objective, silvus_reopt_status->new_objective, silvus_reopt_status->solve_time_ms, silvus_reopt_status->freq_changes_count, silvus_reopt_status->old_freq_mhz, silvus_reopt_status->new_freq_mhz);
}

/**
 * @brief Encode a silvus_reopt_status struct on a channel
 *
 * @param system_id ID of this system
 * @param component_id ID of this component (e.g. 200 for IMU)
 * @param chan The MAVLink channel this message will be sent over
 * @param msg The MAVLink message to compress the data into
 * @param silvus_reopt_status C-struct to read the message contents from
 */
static inline uint16_t mavlink_msg_silvus_reopt_status_encode_chan(uint8_t system_id, uint8_t component_id, uint8_t chan, mavlink_message_t* msg, const mavlink_silvus_reopt_status_t* silvus_reopt_status)
{
    return mavlink_msg_silvus_reopt_status_pack_chan(system_id, component_id, chan, msg, silvus_reopt_status->timestamp_ms, silvus_reopt_status->cycle_id, silvus_reopt_status->status, silvus_reopt_status->trigger_type, silvus_reopt_status->trigger_source_id, silvus_reopt_status->prev_objective, silvus_reopt_status->new_objective, silvus_reopt_status->solve_time_ms, silvus_reopt_status->freq_changes_count, silvus_reopt_status->old_freq_mhz, silvus_reopt_status->new_freq_mhz);
}

/**
 * @brief Encode a silvus_reopt_status struct with provided status structure
 *
 * @param system_id ID of this system
 * @param component_id ID of this component (e.g. 200 for IMU)
 * @param status MAVLink status structure
 * @param msg The MAVLink message to compress the data into
 * @param silvus_reopt_status C-struct to read the message contents from
 */
static inline uint16_t mavlink_msg_silvus_reopt_status_encode_status(uint8_t system_id, uint8_t component_id, mavlink_status_t* _status, mavlink_message_t* msg, const mavlink_silvus_reopt_status_t* silvus_reopt_status)
{
    return mavlink_msg_silvus_reopt_status_pack_status(system_id, component_id, _status, msg,  silvus_reopt_status->timestamp_ms, silvus_reopt_status->cycle_id, silvus_reopt_status->status, silvus_reopt_status->trigger_type, silvus_reopt_status->trigger_source_id, silvus_reopt_status->prev_objective, silvus_reopt_status->new_objective, silvus_reopt_status->solve_time_ms, silvus_reopt_status->freq_changes_count, silvus_reopt_status->old_freq_mhz, silvus_reopt_status->new_freq_mhz);
}

/**
 * @brief Send a silvus_reopt_status message
 * @param chan MAVLink channel to send the message
 *
 * @param timestamp_ms  Timestamp in milliseconds since boot
 * @param cycle_id  Reoptimization cycle ID
 * @param status  0=SUCCESS, 1=ROLLED_BACK, 2=DEGRADED, 3=FAILED
 * @param trigger_type  0=PER_HIGH, 1=SNR_LOW, 2=ETX_HIGH, 3=HOP_INCREASE, 4=LINK_LOST, 5=MANUAL, 6=PERIODIC
 * @param trigger_source_id  Trigger source radio ID
 * @param prev_objective  Previous objective value
 * @param new_objective  New objective value
 * @param solve_time_ms  Solve time in milliseconds
 * @param freq_changes_count  Number of frequency changes
 * @param old_freq_mhz  Old frequencies (MHz)
 * @param new_freq_mhz  New frequencies (MHz)
 */
#ifdef MAVLINK_USE_CONVENIENCE_FUNCTIONS

static inline void mavlink_msg_silvus_reopt_status_send(mavlink_channel_t chan, uint32_t timestamp_ms, uint16_t cycle_id, uint8_t status, uint8_t trigger_type, uint8_t trigger_source_id, float prev_objective, float new_objective, uint32_t solve_time_ms, uint8_t freq_changes_count, const uint16_t *old_freq_mhz, const uint16_t *new_freq_mhz)
{
#if MAVLINK_NEED_BYTE_SWAP || !MAVLINK_ALIGNED_FIELDS
    char buf[MAVLINK_MSG_ID_SILVUS_REOPT_STATUS_LEN];
    _mav_put_uint32_t(buf, 0, timestamp_ms);
    _mav_put_float(buf, 4, prev_objective);
    _mav_put_float(buf, 8, new_objective);
    _mav_put_uint32_t(buf, 12, solve_time_ms);
    _mav_put_uint16_t(buf, 16, cycle_id);
    _mav_put_uint8_t(buf, 50, status);
    _mav_put_uint8_t(buf, 51, trigger_type);
    _mav_put_uint8_t(buf, 52, trigger_source_id);
    _mav_put_uint8_t(buf, 53, freq_changes_count);
    _mav_put_uint16_t_array(buf, 18, old_freq_mhz, 8);
    _mav_put_uint16_t_array(buf, 34, new_freq_mhz, 8);
    _mav_finalize_message_chan_send(chan, MAVLINK_MSG_ID_SILVUS_REOPT_STATUS, buf, MAVLINK_MSG_ID_SILVUS_REOPT_STATUS_MIN_LEN, MAVLINK_MSG_ID_SILVUS_REOPT_STATUS_LEN, MAVLINK_MSG_ID_SILVUS_REOPT_STATUS_CRC);
#else
    mavlink_silvus_reopt_status_t packet;
    packet.timestamp_ms = timestamp_ms;
    packet.prev_objective = prev_objective;
    packet.new_objective = new_objective;
    packet.solve_time_ms = solve_time_ms;
    packet.cycle_id = cycle_id;
    packet.status = status;
    packet.trigger_type = trigger_type;
    packet.trigger_source_id = trigger_source_id;
    packet.freq_changes_count = freq_changes_count;
    mav_array_memcpy(packet.old_freq_mhz, old_freq_mhz, sizeof(uint16_t)*8);
    mav_array_memcpy(packet.new_freq_mhz, new_freq_mhz, sizeof(uint16_t)*8);
    _mav_finalize_message_chan_send(chan, MAVLINK_MSG_ID_SILVUS_REOPT_STATUS, (const char *)&packet, MAVLINK_MSG_ID_SILVUS_REOPT_STATUS_MIN_LEN, MAVLINK_MSG_ID_SILVUS_REOPT_STATUS_LEN, MAVLINK_MSG_ID_SILVUS_REOPT_STATUS_CRC);
#endif
}

/**
 * @brief Send a silvus_reopt_status message
 * @param chan MAVLink channel to send the message
 * @param struct The MAVLink struct to serialize
 */
static inline void mavlink_msg_silvus_reopt_status_send_struct(mavlink_channel_t chan, const mavlink_silvus_reopt_status_t* silvus_reopt_status)
{
#if MAVLINK_NEED_BYTE_SWAP || !MAVLINK_ALIGNED_FIELDS
    mavlink_msg_silvus_reopt_status_send(chan, silvus_reopt_status->timestamp_ms, silvus_reopt_status->cycle_id, silvus_reopt_status->status, silvus_reopt_status->trigger_type, silvus_reopt_status->trigger_source_id, silvus_reopt_status->prev_objective, silvus_reopt_status->new_objective, silvus_reopt_status->solve_time_ms, silvus_reopt_status->freq_changes_count, silvus_reopt_status->old_freq_mhz, silvus_reopt_status->new_freq_mhz);
#else
    _mav_finalize_message_chan_send(chan, MAVLINK_MSG_ID_SILVUS_REOPT_STATUS, (const char *)silvus_reopt_status, MAVLINK_MSG_ID_SILVUS_REOPT_STATUS_MIN_LEN, MAVLINK_MSG_ID_SILVUS_REOPT_STATUS_LEN, MAVLINK_MSG_ID_SILVUS_REOPT_STATUS_CRC);
#endif
}

#if MAVLINK_MSG_ID_SILVUS_REOPT_STATUS_LEN <= MAVLINK_MAX_PAYLOAD_LEN
/*
  This variant of _send() can be used to save stack space by reusing
  memory from the receive buffer.  The caller provides a
  mavlink_message_t which is the size of a full mavlink message. This
  is usually the receive buffer for the channel, and allows a reply to an
  incoming message with minimum stack space usage.
 */
static inline void mavlink_msg_silvus_reopt_status_send_buf(mavlink_message_t *msgbuf, mavlink_channel_t chan,  uint32_t timestamp_ms, uint16_t cycle_id, uint8_t status, uint8_t trigger_type, uint8_t trigger_source_id, float prev_objective, float new_objective, uint32_t solve_time_ms, uint8_t freq_changes_count, const uint16_t *old_freq_mhz, const uint16_t *new_freq_mhz)
{
#if MAVLINK_NEED_BYTE_SWAP || !MAVLINK_ALIGNED_FIELDS
    char *buf = (char *)msgbuf;
    _mav_put_uint32_t(buf, 0, timestamp_ms);
    _mav_put_float(buf, 4, prev_objective);
    _mav_put_float(buf, 8, new_objective);
    _mav_put_uint32_t(buf, 12, solve_time_ms);
    _mav_put_uint16_t(buf, 16, cycle_id);
    _mav_put_uint8_t(buf, 50, status);
    _mav_put_uint8_t(buf, 51, trigger_type);
    _mav_put_uint8_t(buf, 52, trigger_source_id);
    _mav_put_uint8_t(buf, 53, freq_changes_count);
    _mav_put_uint16_t_array(buf, 18, old_freq_mhz, 8);
    _mav_put_uint16_t_array(buf, 34, new_freq_mhz, 8);
    _mav_finalize_message_chan_send(chan, MAVLINK_MSG_ID_SILVUS_REOPT_STATUS, buf, MAVLINK_MSG_ID_SILVUS_REOPT_STATUS_MIN_LEN, MAVLINK_MSG_ID_SILVUS_REOPT_STATUS_LEN, MAVLINK_MSG_ID_SILVUS_REOPT_STATUS_CRC);
#else
    mavlink_silvus_reopt_status_t *packet = (mavlink_silvus_reopt_status_t *)msgbuf;
    packet->timestamp_ms = timestamp_ms;
    packet->prev_objective = prev_objective;
    packet->new_objective = new_objective;
    packet->solve_time_ms = solve_time_ms;
    packet->cycle_id = cycle_id;
    packet->status = status;
    packet->trigger_type = trigger_type;
    packet->trigger_source_id = trigger_source_id;
    packet->freq_changes_count = freq_changes_count;
    mav_array_memcpy(packet->old_freq_mhz, old_freq_mhz, sizeof(uint16_t)*8);
    mav_array_memcpy(packet->new_freq_mhz, new_freq_mhz, sizeof(uint16_t)*8);
    _mav_finalize_message_chan_send(chan, MAVLINK_MSG_ID_SILVUS_REOPT_STATUS, (const char *)packet, MAVLINK_MSG_ID_SILVUS_REOPT_STATUS_MIN_LEN, MAVLINK_MSG_ID_SILVUS_REOPT_STATUS_LEN, MAVLINK_MSG_ID_SILVUS_REOPT_STATUS_CRC);
#endif
}
#endif

#endif

// MESSAGE SILVUS_REOPT_STATUS UNPACKING


/**
 * @brief Get field timestamp_ms from silvus_reopt_status message
 *
 * @return  Timestamp in milliseconds since boot
 */
static inline uint32_t mavlink_msg_silvus_reopt_status_get_timestamp_ms(const mavlink_message_t* msg)
{
    return _MAV_RETURN_uint32_t(msg,  0);
}

/**
 * @brief Get field cycle_id from silvus_reopt_status message
 *
 * @return  Reoptimization cycle ID
 */
static inline uint16_t mavlink_msg_silvus_reopt_status_get_cycle_id(const mavlink_message_t* msg)
{
    return _MAV_RETURN_uint16_t(msg,  16);
}

/**
 * @brief Get field status from silvus_reopt_status message
 *
 * @return  0=SUCCESS, 1=ROLLED_BACK, 2=DEGRADED, 3=FAILED
 */
static inline uint8_t mavlink_msg_silvus_reopt_status_get_status(const mavlink_message_t* msg)
{
    return _MAV_RETURN_uint8_t(msg,  50);
}

/**
 * @brief Get field trigger_type from silvus_reopt_status message
 *
 * @return  0=PER_HIGH, 1=SNR_LOW, 2=ETX_HIGH, 3=HOP_INCREASE, 4=LINK_LOST, 5=MANUAL, 6=PERIODIC
 */
static inline uint8_t mavlink_msg_silvus_reopt_status_get_trigger_type(const mavlink_message_t* msg)
{
    return _MAV_RETURN_uint8_t(msg,  51);
}

/**
 * @brief Get field trigger_source_id from silvus_reopt_status message
 *
 * @return  Trigger source radio ID
 */
static inline uint8_t mavlink_msg_silvus_reopt_status_get_trigger_source_id(const mavlink_message_t* msg)
{
    return _MAV_RETURN_uint8_t(msg,  52);
}

/**
 * @brief Get field prev_objective from silvus_reopt_status message
 *
 * @return  Previous objective value
 */
static inline float mavlink_msg_silvus_reopt_status_get_prev_objective(const mavlink_message_t* msg)
{
    return _MAV_RETURN_float(msg,  4);
}

/**
 * @brief Get field new_objective from silvus_reopt_status message
 *
 * @return  New objective value
 */
static inline float mavlink_msg_silvus_reopt_status_get_new_objective(const mavlink_message_t* msg)
{
    return _MAV_RETURN_float(msg,  8);
}

/**
 * @brief Get field solve_time_ms from silvus_reopt_status message
 *
 * @return  Solve time in milliseconds
 */
static inline uint32_t mavlink_msg_silvus_reopt_status_get_solve_time_ms(const mavlink_message_t* msg)
{
    return _MAV_RETURN_uint32_t(msg,  12);
}

/**
 * @brief Get field freq_changes_count from silvus_reopt_status message
 *
 * @return  Number of frequency changes
 */
static inline uint8_t mavlink_msg_silvus_reopt_status_get_freq_changes_count(const mavlink_message_t* msg)
{
    return _MAV_RETURN_uint8_t(msg,  53);
}

/**
 * @brief Get field old_freq_mhz from silvus_reopt_status message
 *
 * @return  Old frequencies (MHz)
 */
static inline uint16_t mavlink_msg_silvus_reopt_status_get_old_freq_mhz(const mavlink_message_t* msg, uint16_t *old_freq_mhz)
{
    return _MAV_RETURN_uint16_t_array(msg, old_freq_mhz, 8,  18);
}

/**
 * @brief Get field new_freq_mhz from silvus_reopt_status message
 *
 * @return  New frequencies (MHz)
 */
static inline uint16_t mavlink_msg_silvus_reopt_status_get_new_freq_mhz(const mavlink_message_t* msg, uint16_t *new_freq_mhz)
{
    return _MAV_RETURN_uint16_t_array(msg, new_freq_mhz, 8,  34);
}

/**
 * @brief Decode a silvus_reopt_status message into a struct
 *
 * @param msg The message to decode
 * @param silvus_reopt_status C-struct to decode the message contents into
 */
static inline void mavlink_msg_silvus_reopt_status_decode(const mavlink_message_t* msg, mavlink_silvus_reopt_status_t* silvus_reopt_status)
{
#if MAVLINK_NEED_BYTE_SWAP || !MAVLINK_ALIGNED_FIELDS
    silvus_reopt_status->timestamp_ms = mavlink_msg_silvus_reopt_status_get_timestamp_ms(msg);
    silvus_reopt_status->prev_objective = mavlink_msg_silvus_reopt_status_get_prev_objective(msg);
    silvus_reopt_status->new_objective = mavlink_msg_silvus_reopt_status_get_new_objective(msg);
    silvus_reopt_status->solve_time_ms = mavlink_msg_silvus_reopt_status_get_solve_time_ms(msg);
    silvus_reopt_status->cycle_id = mavlink_msg_silvus_reopt_status_get_cycle_id(msg);
    mavlink_msg_silvus_reopt_status_get_old_freq_mhz(msg, silvus_reopt_status->old_freq_mhz);
    mavlink_msg_silvus_reopt_status_get_new_freq_mhz(msg, silvus_reopt_status->new_freq_mhz);
    silvus_reopt_status->status = mavlink_msg_silvus_reopt_status_get_status(msg);
    silvus_reopt_status->trigger_type = mavlink_msg_silvus_reopt_status_get_trigger_type(msg);
    silvus_reopt_status->trigger_source_id = mavlink_msg_silvus_reopt_status_get_trigger_source_id(msg);
    silvus_reopt_status->freq_changes_count = mavlink_msg_silvus_reopt_status_get_freq_changes_count(msg);
#else
        uint8_t len = msg->len < MAVLINK_MSG_ID_SILVUS_REOPT_STATUS_LEN? msg->len : MAVLINK_MSG_ID_SILVUS_REOPT_STATUS_LEN;
        memset(silvus_reopt_status, 0, MAVLINK_MSG_ID_SILVUS_REOPT_STATUS_LEN);
    memcpy(silvus_reopt_status, _MAV_PAYLOAD(msg), len);
#endif
}
