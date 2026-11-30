#pragma once
// MESSAGE SILVUS_CHANNEL_CMD PACKING

#include <stdint.h>

#define MAVLINK_MSG_ID_SILVUS_CHANNEL_CMD 30012


typedef struct __mavlink_silvus_channel_cmd_t {
 uint32_t timestamp_ms; /*<  Timestamp in milliseconds since boot*/
 uint32_t valid_from_ms; /*<  Valid from timestamp (ms)*/
 uint32_t valid_until_ms; /*<  Valid until timestamp (ms, 0=indefinite)*/
 uint16_t channel_mhz; /*<  Channel frequency (MHz)*/
 uint8_t target_radio_id; /*<  Target radio ID (0=broadcast all)*/
 uint8_t bandwidth_mhz; /*<  Bandwidth (MHz)*/
 uint8_t tx_power_dbm; /*<  TX power (dBm)*/
 uint8_t priority; /*<  Priority: 0=normal, 1=high, 2=emergency*/
} mavlink_silvus_channel_cmd_t;

#define MAVLINK_MSG_ID_SILVUS_CHANNEL_CMD_LEN 18
#define MAVLINK_MSG_ID_SILVUS_CHANNEL_CMD_MIN_LEN 18
#define MAVLINK_MSG_ID_30012_LEN 18
#define MAVLINK_MSG_ID_30012_MIN_LEN 18

#define MAVLINK_MSG_ID_SILVUS_CHANNEL_CMD_CRC 129
#define MAVLINK_MSG_ID_30012_CRC 129



#if MAVLINK_COMMAND_24BIT
#define MAVLINK_MESSAGE_INFO_SILVUS_CHANNEL_CMD { \
    30012, \
    "SILVUS_CHANNEL_CMD", \
    8, \
    {  { "timestamp_ms", NULL, MAVLINK_TYPE_UINT32_T, 0, 0, offsetof(mavlink_silvus_channel_cmd_t, timestamp_ms) }, \
         { "target_radio_id", NULL, MAVLINK_TYPE_UINT8_T, 0, 14, offsetof(mavlink_silvus_channel_cmd_t, target_radio_id) }, \
         { "channel_mhz", NULL, MAVLINK_TYPE_UINT16_T, 0, 12, offsetof(mavlink_silvus_channel_cmd_t, channel_mhz) }, \
         { "bandwidth_mhz", NULL, MAVLINK_TYPE_UINT8_T, 0, 15, offsetof(mavlink_silvus_channel_cmd_t, bandwidth_mhz) }, \
         { "tx_power_dbm", NULL, MAVLINK_TYPE_UINT8_T, 0, 16, offsetof(mavlink_silvus_channel_cmd_t, tx_power_dbm) }, \
         { "priority", NULL, MAVLINK_TYPE_UINT8_T, 0, 17, offsetof(mavlink_silvus_channel_cmd_t, priority) }, \
         { "valid_from_ms", NULL, MAVLINK_TYPE_UINT32_T, 0, 4, offsetof(mavlink_silvus_channel_cmd_t, valid_from_ms) }, \
         { "valid_until_ms", NULL, MAVLINK_TYPE_UINT32_T, 0, 8, offsetof(mavlink_silvus_channel_cmd_t, valid_until_ms) }, \
         } \
}
#else
#define MAVLINK_MESSAGE_INFO_SILVUS_CHANNEL_CMD { \
    "SILVUS_CHANNEL_CMD", \
    8, \
    {  { "timestamp_ms", NULL, MAVLINK_TYPE_UINT32_T, 0, 0, offsetof(mavlink_silvus_channel_cmd_t, timestamp_ms) }, \
         { "target_radio_id", NULL, MAVLINK_TYPE_UINT8_T, 0, 14, offsetof(mavlink_silvus_channel_cmd_t, target_radio_id) }, \
         { "channel_mhz", NULL, MAVLINK_TYPE_UINT16_T, 0, 12, offsetof(mavlink_silvus_channel_cmd_t, channel_mhz) }, \
         { "bandwidth_mhz", NULL, MAVLINK_TYPE_UINT8_T, 0, 15, offsetof(mavlink_silvus_channel_cmd_t, bandwidth_mhz) }, \
         { "tx_power_dbm", NULL, MAVLINK_TYPE_UINT8_T, 0, 16, offsetof(mavlink_silvus_channel_cmd_t, tx_power_dbm) }, \
         { "priority", NULL, MAVLINK_TYPE_UINT8_T, 0, 17, offsetof(mavlink_silvus_channel_cmd_t, priority) }, \
         { "valid_from_ms", NULL, MAVLINK_TYPE_UINT32_T, 0, 4, offsetof(mavlink_silvus_channel_cmd_t, valid_from_ms) }, \
         { "valid_until_ms", NULL, MAVLINK_TYPE_UINT32_T, 0, 8, offsetof(mavlink_silvus_channel_cmd_t, valid_until_ms) }, \
         } \
}
#endif

/**
 * @brief Pack a silvus_channel_cmd message
 * @param system_id ID of this system
 * @param component_id ID of this component (e.g. 200 for IMU)
 * @param msg The MAVLink message to compress the data into
 *
 * @param timestamp_ms  Timestamp in milliseconds since boot
 * @param target_radio_id  Target radio ID (0=broadcast all)
 * @param channel_mhz  Channel frequency (MHz)
 * @param bandwidth_mhz  Bandwidth (MHz)
 * @param tx_power_dbm  TX power (dBm)
 * @param priority  Priority: 0=normal, 1=high, 2=emergency
 * @param valid_from_ms  Valid from timestamp (ms)
 * @param valid_until_ms  Valid until timestamp (ms, 0=indefinite)
 * @return length of the message in bytes (excluding serial stream start sign)
 */
static inline uint16_t mavlink_msg_silvus_channel_cmd_pack(uint8_t system_id, uint8_t component_id, mavlink_message_t* msg,
                               uint32_t timestamp_ms, uint8_t target_radio_id, uint16_t channel_mhz, uint8_t bandwidth_mhz, uint8_t tx_power_dbm, uint8_t priority, uint32_t valid_from_ms, uint32_t valid_until_ms)
{
#if MAVLINK_NEED_BYTE_SWAP || !MAVLINK_ALIGNED_FIELDS
    char buf[MAVLINK_MSG_ID_SILVUS_CHANNEL_CMD_LEN];
    _mav_put_uint32_t(buf, 0, timestamp_ms);
    _mav_put_uint32_t(buf, 4, valid_from_ms);
    _mav_put_uint32_t(buf, 8, valid_until_ms);
    _mav_put_uint16_t(buf, 12, channel_mhz);
    _mav_put_uint8_t(buf, 14, target_radio_id);
    _mav_put_uint8_t(buf, 15, bandwidth_mhz);
    _mav_put_uint8_t(buf, 16, tx_power_dbm);
    _mav_put_uint8_t(buf, 17, priority);

        memcpy(_MAV_PAYLOAD_NON_CONST(msg), buf, MAVLINK_MSG_ID_SILVUS_CHANNEL_CMD_LEN);
#else
    mavlink_silvus_channel_cmd_t packet;
    packet.timestamp_ms = timestamp_ms;
    packet.valid_from_ms = valid_from_ms;
    packet.valid_until_ms = valid_until_ms;
    packet.channel_mhz = channel_mhz;
    packet.target_radio_id = target_radio_id;
    packet.bandwidth_mhz = bandwidth_mhz;
    packet.tx_power_dbm = tx_power_dbm;
    packet.priority = priority;

        memcpy(_MAV_PAYLOAD_NON_CONST(msg), &packet, MAVLINK_MSG_ID_SILVUS_CHANNEL_CMD_LEN);
#endif

    msg->msgid = MAVLINK_MSG_ID_SILVUS_CHANNEL_CMD;
    return mavlink_finalize_message(msg, system_id, component_id, MAVLINK_MSG_ID_SILVUS_CHANNEL_CMD_MIN_LEN, MAVLINK_MSG_ID_SILVUS_CHANNEL_CMD_LEN, MAVLINK_MSG_ID_SILVUS_CHANNEL_CMD_CRC);
}

/**
 * @brief Pack a silvus_channel_cmd message
 * @param system_id ID of this system
 * @param component_id ID of this component (e.g. 200 for IMU)
 * @param status MAVLink status structure
 * @param msg The MAVLink message to compress the data into
 *
 * @param timestamp_ms  Timestamp in milliseconds since boot
 * @param target_radio_id  Target radio ID (0=broadcast all)
 * @param channel_mhz  Channel frequency (MHz)
 * @param bandwidth_mhz  Bandwidth (MHz)
 * @param tx_power_dbm  TX power (dBm)
 * @param priority  Priority: 0=normal, 1=high, 2=emergency
 * @param valid_from_ms  Valid from timestamp (ms)
 * @param valid_until_ms  Valid until timestamp (ms, 0=indefinite)
 * @return length of the message in bytes (excluding serial stream start sign)
 */
static inline uint16_t mavlink_msg_silvus_channel_cmd_pack_status(uint8_t system_id, uint8_t component_id, mavlink_status_t *_status, mavlink_message_t* msg,
                               uint32_t timestamp_ms, uint8_t target_radio_id, uint16_t channel_mhz, uint8_t bandwidth_mhz, uint8_t tx_power_dbm, uint8_t priority, uint32_t valid_from_ms, uint32_t valid_until_ms)
{
#if MAVLINK_NEED_BYTE_SWAP || !MAVLINK_ALIGNED_FIELDS
    char buf[MAVLINK_MSG_ID_SILVUS_CHANNEL_CMD_LEN];
    _mav_put_uint32_t(buf, 0, timestamp_ms);
    _mav_put_uint32_t(buf, 4, valid_from_ms);
    _mav_put_uint32_t(buf, 8, valid_until_ms);
    _mav_put_uint16_t(buf, 12, channel_mhz);
    _mav_put_uint8_t(buf, 14, target_radio_id);
    _mav_put_uint8_t(buf, 15, bandwidth_mhz);
    _mav_put_uint8_t(buf, 16, tx_power_dbm);
    _mav_put_uint8_t(buf, 17, priority);

        memcpy(_MAV_PAYLOAD_NON_CONST(msg), buf, MAVLINK_MSG_ID_SILVUS_CHANNEL_CMD_LEN);
#else
    mavlink_silvus_channel_cmd_t packet;
    packet.timestamp_ms = timestamp_ms;
    packet.valid_from_ms = valid_from_ms;
    packet.valid_until_ms = valid_until_ms;
    packet.channel_mhz = channel_mhz;
    packet.target_radio_id = target_radio_id;
    packet.bandwidth_mhz = bandwidth_mhz;
    packet.tx_power_dbm = tx_power_dbm;
    packet.priority = priority;

        memcpy(_MAV_PAYLOAD_NON_CONST(msg), &packet, MAVLINK_MSG_ID_SILVUS_CHANNEL_CMD_LEN);
#endif

    msg->msgid = MAVLINK_MSG_ID_SILVUS_CHANNEL_CMD;
#if MAVLINK_CRC_EXTRA
    return mavlink_finalize_message_buffer(msg, system_id, component_id, _status, MAVLINK_MSG_ID_SILVUS_CHANNEL_CMD_MIN_LEN, MAVLINK_MSG_ID_SILVUS_CHANNEL_CMD_LEN, MAVLINK_MSG_ID_SILVUS_CHANNEL_CMD_CRC);
#else
    return mavlink_finalize_message_buffer(msg, system_id, component_id, _status, MAVLINK_MSG_ID_SILVUS_CHANNEL_CMD_MIN_LEN, MAVLINK_MSG_ID_SILVUS_CHANNEL_CMD_LEN);
#endif
}

/**
 * @brief Pack a silvus_channel_cmd message on a channel
 * @param system_id ID of this system
 * @param component_id ID of this component (e.g. 200 for IMU)
 * @param chan The MAVLink channel this message will be sent over
 * @param msg The MAVLink message to compress the data into
 * @param timestamp_ms  Timestamp in milliseconds since boot
 * @param target_radio_id  Target radio ID (0=broadcast all)
 * @param channel_mhz  Channel frequency (MHz)
 * @param bandwidth_mhz  Bandwidth (MHz)
 * @param tx_power_dbm  TX power (dBm)
 * @param priority  Priority: 0=normal, 1=high, 2=emergency
 * @param valid_from_ms  Valid from timestamp (ms)
 * @param valid_until_ms  Valid until timestamp (ms, 0=indefinite)
 * @return length of the message in bytes (excluding serial stream start sign)
 */
static inline uint16_t mavlink_msg_silvus_channel_cmd_pack_chan(uint8_t system_id, uint8_t component_id, uint8_t chan,
                               mavlink_message_t* msg,
                                   uint32_t timestamp_ms,uint8_t target_radio_id,uint16_t channel_mhz,uint8_t bandwidth_mhz,uint8_t tx_power_dbm,uint8_t priority,uint32_t valid_from_ms,uint32_t valid_until_ms)
{
#if MAVLINK_NEED_BYTE_SWAP || !MAVLINK_ALIGNED_FIELDS
    char buf[MAVLINK_MSG_ID_SILVUS_CHANNEL_CMD_LEN];
    _mav_put_uint32_t(buf, 0, timestamp_ms);
    _mav_put_uint32_t(buf, 4, valid_from_ms);
    _mav_put_uint32_t(buf, 8, valid_until_ms);
    _mav_put_uint16_t(buf, 12, channel_mhz);
    _mav_put_uint8_t(buf, 14, target_radio_id);
    _mav_put_uint8_t(buf, 15, bandwidth_mhz);
    _mav_put_uint8_t(buf, 16, tx_power_dbm);
    _mav_put_uint8_t(buf, 17, priority);

        memcpy(_MAV_PAYLOAD_NON_CONST(msg), buf, MAVLINK_MSG_ID_SILVUS_CHANNEL_CMD_LEN);
#else
    mavlink_silvus_channel_cmd_t packet;
    packet.timestamp_ms = timestamp_ms;
    packet.valid_from_ms = valid_from_ms;
    packet.valid_until_ms = valid_until_ms;
    packet.channel_mhz = channel_mhz;
    packet.target_radio_id = target_radio_id;
    packet.bandwidth_mhz = bandwidth_mhz;
    packet.tx_power_dbm = tx_power_dbm;
    packet.priority = priority;

        memcpy(_MAV_PAYLOAD_NON_CONST(msg), &packet, MAVLINK_MSG_ID_SILVUS_CHANNEL_CMD_LEN);
#endif

    msg->msgid = MAVLINK_MSG_ID_SILVUS_CHANNEL_CMD;
    return mavlink_finalize_message_chan(msg, system_id, component_id, chan, MAVLINK_MSG_ID_SILVUS_CHANNEL_CMD_MIN_LEN, MAVLINK_MSG_ID_SILVUS_CHANNEL_CMD_LEN, MAVLINK_MSG_ID_SILVUS_CHANNEL_CMD_CRC);
}

/**
 * @brief Encode a silvus_channel_cmd struct
 *
 * @param system_id ID of this system
 * @param component_id ID of this component (e.g. 200 for IMU)
 * @param msg The MAVLink message to compress the data into
 * @param silvus_channel_cmd C-struct to read the message contents from
 */
static inline uint16_t mavlink_msg_silvus_channel_cmd_encode(uint8_t system_id, uint8_t component_id, mavlink_message_t* msg, const mavlink_silvus_channel_cmd_t* silvus_channel_cmd)
{
    return mavlink_msg_silvus_channel_cmd_pack(system_id, component_id, msg, silvus_channel_cmd->timestamp_ms, silvus_channel_cmd->target_radio_id, silvus_channel_cmd->channel_mhz, silvus_channel_cmd->bandwidth_mhz, silvus_channel_cmd->tx_power_dbm, silvus_channel_cmd->priority, silvus_channel_cmd->valid_from_ms, silvus_channel_cmd->valid_until_ms);
}

/**
 * @brief Encode a silvus_channel_cmd struct on a channel
 *
 * @param system_id ID of this system
 * @param component_id ID of this component (e.g. 200 for IMU)
 * @param chan The MAVLink channel this message will be sent over
 * @param msg The MAVLink message to compress the data into
 * @param silvus_channel_cmd C-struct to read the message contents from
 */
static inline uint16_t mavlink_msg_silvus_channel_cmd_encode_chan(uint8_t system_id, uint8_t component_id, uint8_t chan, mavlink_message_t* msg, const mavlink_silvus_channel_cmd_t* silvus_channel_cmd)
{
    return mavlink_msg_silvus_channel_cmd_pack_chan(system_id, component_id, chan, msg, silvus_channel_cmd->timestamp_ms, silvus_channel_cmd->target_radio_id, silvus_channel_cmd->channel_mhz, silvus_channel_cmd->bandwidth_mhz, silvus_channel_cmd->tx_power_dbm, silvus_channel_cmd->priority, silvus_channel_cmd->valid_from_ms, silvus_channel_cmd->valid_until_ms);
}

/**
 * @brief Encode a silvus_channel_cmd struct with provided status structure
 *
 * @param system_id ID of this system
 * @param component_id ID of this component (e.g. 200 for IMU)
 * @param status MAVLink status structure
 * @param msg The MAVLink message to compress the data into
 * @param silvus_channel_cmd C-struct to read the message contents from
 */
static inline uint16_t mavlink_msg_silvus_channel_cmd_encode_status(uint8_t system_id, uint8_t component_id, mavlink_status_t* _status, mavlink_message_t* msg, const mavlink_silvus_channel_cmd_t* silvus_channel_cmd)
{
    return mavlink_msg_silvus_channel_cmd_pack_status(system_id, component_id, _status, msg,  silvus_channel_cmd->timestamp_ms, silvus_channel_cmd->target_radio_id, silvus_channel_cmd->channel_mhz, silvus_channel_cmd->bandwidth_mhz, silvus_channel_cmd->tx_power_dbm, silvus_channel_cmd->priority, silvus_channel_cmd->valid_from_ms, silvus_channel_cmd->valid_until_ms);
}

/**
 * @brief Send a silvus_channel_cmd message
 * @param chan MAVLink channel to send the message
 *
 * @param timestamp_ms  Timestamp in milliseconds since boot
 * @param target_radio_id  Target radio ID (0=broadcast all)
 * @param channel_mhz  Channel frequency (MHz)
 * @param bandwidth_mhz  Bandwidth (MHz)
 * @param tx_power_dbm  TX power (dBm)
 * @param priority  Priority: 0=normal, 1=high, 2=emergency
 * @param valid_from_ms  Valid from timestamp (ms)
 * @param valid_until_ms  Valid until timestamp (ms, 0=indefinite)
 */
#ifdef MAVLINK_USE_CONVENIENCE_FUNCTIONS

static inline void mavlink_msg_silvus_channel_cmd_send(mavlink_channel_t chan, uint32_t timestamp_ms, uint8_t target_radio_id, uint16_t channel_mhz, uint8_t bandwidth_mhz, uint8_t tx_power_dbm, uint8_t priority, uint32_t valid_from_ms, uint32_t valid_until_ms)
{
#if MAVLINK_NEED_BYTE_SWAP || !MAVLINK_ALIGNED_FIELDS
    char buf[MAVLINK_MSG_ID_SILVUS_CHANNEL_CMD_LEN];
    _mav_put_uint32_t(buf, 0, timestamp_ms);
    _mav_put_uint32_t(buf, 4, valid_from_ms);
    _mav_put_uint32_t(buf, 8, valid_until_ms);
    _mav_put_uint16_t(buf, 12, channel_mhz);
    _mav_put_uint8_t(buf, 14, target_radio_id);
    _mav_put_uint8_t(buf, 15, bandwidth_mhz);
    _mav_put_uint8_t(buf, 16, tx_power_dbm);
    _mav_put_uint8_t(buf, 17, priority);

    _mav_finalize_message_chan_send(chan, MAVLINK_MSG_ID_SILVUS_CHANNEL_CMD, buf, MAVLINK_MSG_ID_SILVUS_CHANNEL_CMD_MIN_LEN, MAVLINK_MSG_ID_SILVUS_CHANNEL_CMD_LEN, MAVLINK_MSG_ID_SILVUS_CHANNEL_CMD_CRC);
#else
    mavlink_silvus_channel_cmd_t packet;
    packet.timestamp_ms = timestamp_ms;
    packet.valid_from_ms = valid_from_ms;
    packet.valid_until_ms = valid_until_ms;
    packet.channel_mhz = channel_mhz;
    packet.target_radio_id = target_radio_id;
    packet.bandwidth_mhz = bandwidth_mhz;
    packet.tx_power_dbm = tx_power_dbm;
    packet.priority = priority;

    _mav_finalize_message_chan_send(chan, MAVLINK_MSG_ID_SILVUS_CHANNEL_CMD, (const char *)&packet, MAVLINK_MSG_ID_SILVUS_CHANNEL_CMD_MIN_LEN, MAVLINK_MSG_ID_SILVUS_CHANNEL_CMD_LEN, MAVLINK_MSG_ID_SILVUS_CHANNEL_CMD_CRC);
#endif
}

/**
 * @brief Send a silvus_channel_cmd message
 * @param chan MAVLink channel to send the message
 * @param struct The MAVLink struct to serialize
 */
static inline void mavlink_msg_silvus_channel_cmd_send_struct(mavlink_channel_t chan, const mavlink_silvus_channel_cmd_t* silvus_channel_cmd)
{
#if MAVLINK_NEED_BYTE_SWAP || !MAVLINK_ALIGNED_FIELDS
    mavlink_msg_silvus_channel_cmd_send(chan, silvus_channel_cmd->timestamp_ms, silvus_channel_cmd->target_radio_id, silvus_channel_cmd->channel_mhz, silvus_channel_cmd->bandwidth_mhz, silvus_channel_cmd->tx_power_dbm, silvus_channel_cmd->priority, silvus_channel_cmd->valid_from_ms, silvus_channel_cmd->valid_until_ms);
#else
    _mav_finalize_message_chan_send(chan, MAVLINK_MSG_ID_SILVUS_CHANNEL_CMD, (const char *)silvus_channel_cmd, MAVLINK_MSG_ID_SILVUS_CHANNEL_CMD_MIN_LEN, MAVLINK_MSG_ID_SILVUS_CHANNEL_CMD_LEN, MAVLINK_MSG_ID_SILVUS_CHANNEL_CMD_CRC);
#endif
}

#if MAVLINK_MSG_ID_SILVUS_CHANNEL_CMD_LEN <= MAVLINK_MAX_PAYLOAD_LEN
/*
  This variant of _send() can be used to save stack space by reusing
  memory from the receive buffer.  The caller provides a
  mavlink_message_t which is the size of a full mavlink message. This
  is usually the receive buffer for the channel, and allows a reply to an
  incoming message with minimum stack space usage.
 */
static inline void mavlink_msg_silvus_channel_cmd_send_buf(mavlink_message_t *msgbuf, mavlink_channel_t chan,  uint32_t timestamp_ms, uint8_t target_radio_id, uint16_t channel_mhz, uint8_t bandwidth_mhz, uint8_t tx_power_dbm, uint8_t priority, uint32_t valid_from_ms, uint32_t valid_until_ms)
{
#if MAVLINK_NEED_BYTE_SWAP || !MAVLINK_ALIGNED_FIELDS
    char *buf = (char *)msgbuf;
    _mav_put_uint32_t(buf, 0, timestamp_ms);
    _mav_put_uint32_t(buf, 4, valid_from_ms);
    _mav_put_uint32_t(buf, 8, valid_until_ms);
    _mav_put_uint16_t(buf, 12, channel_mhz);
    _mav_put_uint8_t(buf, 14, target_radio_id);
    _mav_put_uint8_t(buf, 15, bandwidth_mhz);
    _mav_put_uint8_t(buf, 16, tx_power_dbm);
    _mav_put_uint8_t(buf, 17, priority);

    _mav_finalize_message_chan_send(chan, MAVLINK_MSG_ID_SILVUS_CHANNEL_CMD, buf, MAVLINK_MSG_ID_SILVUS_CHANNEL_CMD_MIN_LEN, MAVLINK_MSG_ID_SILVUS_CHANNEL_CMD_LEN, MAVLINK_MSG_ID_SILVUS_CHANNEL_CMD_CRC);
#else
    mavlink_silvus_channel_cmd_t *packet = (mavlink_silvus_channel_cmd_t *)msgbuf;
    packet->timestamp_ms = timestamp_ms;
    packet->valid_from_ms = valid_from_ms;
    packet->valid_until_ms = valid_until_ms;
    packet->channel_mhz = channel_mhz;
    packet->target_radio_id = target_radio_id;
    packet->bandwidth_mhz = bandwidth_mhz;
    packet->tx_power_dbm = tx_power_dbm;
    packet->priority = priority;

    _mav_finalize_message_chan_send(chan, MAVLINK_MSG_ID_SILVUS_CHANNEL_CMD, (const char *)packet, MAVLINK_MSG_ID_SILVUS_CHANNEL_CMD_MIN_LEN, MAVLINK_MSG_ID_SILVUS_CHANNEL_CMD_LEN, MAVLINK_MSG_ID_SILVUS_CHANNEL_CMD_CRC);
#endif
}
#endif

#endif

// MESSAGE SILVUS_CHANNEL_CMD UNPACKING


/**
 * @brief Get field timestamp_ms from silvus_channel_cmd message
 *
 * @return  Timestamp in milliseconds since boot
 */
static inline uint32_t mavlink_msg_silvus_channel_cmd_get_timestamp_ms(const mavlink_message_t* msg)
{
    return _MAV_RETURN_uint32_t(msg,  0);
}

/**
 * @brief Get field target_radio_id from silvus_channel_cmd message
 *
 * @return  Target radio ID (0=broadcast all)
 */
static inline uint8_t mavlink_msg_silvus_channel_cmd_get_target_radio_id(const mavlink_message_t* msg)
{
    return _MAV_RETURN_uint8_t(msg,  14);
}

/**
 * @brief Get field channel_mhz from silvus_channel_cmd message
 *
 * @return  Channel frequency (MHz)
 */
static inline uint16_t mavlink_msg_silvus_channel_cmd_get_channel_mhz(const mavlink_message_t* msg)
{
    return _MAV_RETURN_uint16_t(msg,  12);
}

/**
 * @brief Get field bandwidth_mhz from silvus_channel_cmd message
 *
 * @return  Bandwidth (MHz)
 */
static inline uint8_t mavlink_msg_silvus_channel_cmd_get_bandwidth_mhz(const mavlink_message_t* msg)
{
    return _MAV_RETURN_uint8_t(msg,  15);
}

/**
 * @brief Get field tx_power_dbm from silvus_channel_cmd message
 *
 * @return  TX power (dBm)
 */
static inline uint8_t mavlink_msg_silvus_channel_cmd_get_tx_power_dbm(const mavlink_message_t* msg)
{
    return _MAV_RETURN_uint8_t(msg,  16);
}

/**
 * @brief Get field priority from silvus_channel_cmd message
 *
 * @return  Priority: 0=normal, 1=high, 2=emergency
 */
static inline uint8_t mavlink_msg_silvus_channel_cmd_get_priority(const mavlink_message_t* msg)
{
    return _MAV_RETURN_uint8_t(msg,  17);
}

/**
 * @brief Get field valid_from_ms from silvus_channel_cmd message
 *
 * @return  Valid from timestamp (ms)
 */
static inline uint32_t mavlink_msg_silvus_channel_cmd_get_valid_from_ms(const mavlink_message_t* msg)
{
    return _MAV_RETURN_uint32_t(msg,  4);
}

/**
 * @brief Get field valid_until_ms from silvus_channel_cmd message
 *
 * @return  Valid until timestamp (ms, 0=indefinite)
 */
static inline uint32_t mavlink_msg_silvus_channel_cmd_get_valid_until_ms(const mavlink_message_t* msg)
{
    return _MAV_RETURN_uint32_t(msg,  8);
}

/**
 * @brief Decode a silvus_channel_cmd message into a struct
 *
 * @param msg The message to decode
 * @param silvus_channel_cmd C-struct to decode the message contents into
 */
static inline void mavlink_msg_silvus_channel_cmd_decode(const mavlink_message_t* msg, mavlink_silvus_channel_cmd_t* silvus_channel_cmd)
{
#if MAVLINK_NEED_BYTE_SWAP || !MAVLINK_ALIGNED_FIELDS
    silvus_channel_cmd->timestamp_ms = mavlink_msg_silvus_channel_cmd_get_timestamp_ms(msg);
    silvus_channel_cmd->valid_from_ms = mavlink_msg_silvus_channel_cmd_get_valid_from_ms(msg);
    silvus_channel_cmd->valid_until_ms = mavlink_msg_silvus_channel_cmd_get_valid_until_ms(msg);
    silvus_channel_cmd->channel_mhz = mavlink_msg_silvus_channel_cmd_get_channel_mhz(msg);
    silvus_channel_cmd->target_radio_id = mavlink_msg_silvus_channel_cmd_get_target_radio_id(msg);
    silvus_channel_cmd->bandwidth_mhz = mavlink_msg_silvus_channel_cmd_get_bandwidth_mhz(msg);
    silvus_channel_cmd->tx_power_dbm = mavlink_msg_silvus_channel_cmd_get_tx_power_dbm(msg);
    silvus_channel_cmd->priority = mavlink_msg_silvus_channel_cmd_get_priority(msg);
#else
        uint8_t len = msg->len < MAVLINK_MSG_ID_SILVUS_CHANNEL_CMD_LEN? msg->len : MAVLINK_MSG_ID_SILVUS_CHANNEL_CMD_LEN;
        memset(silvus_channel_cmd, 0, MAVLINK_MSG_ID_SILVUS_CHANNEL_CMD_LEN);
    memcpy(silvus_channel_cmd, _MAV_PAYLOAD(msg), len);
#endif
}
