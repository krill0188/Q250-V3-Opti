#pragma once
// MESSAGE SILVUS_LINK_STATUS PACKING

#include <stdint.h>

#define MAVLINK_MSG_ID_SILVUS_LINK_STATUS 30010


typedef struct __mavlink_silvus_link_status_t {
 uint32_t timestamp_ms; /*<  Timestamp in milliseconds since boot*/
 float snr_db_array[8]; /*<  SNR per neighbor (dB)*/
 float per_array[8]; /*<  Packet Error Rate per neighbor*/
 float rssi_dbm_array[8]; /*<  RSSI per neighbor (dBm)*/
 float cpu_usage; /*<  CPU usage percentage*/
 float temperature_c; /*<  Temperature (Celsius)*/
 uint32_t uptime_sec; /*<  Uptime in seconds*/
 uint16_t etx_array[8]; /*<  ETX per neighbor (x100)*/
 uint16_t channel_mhz_array[8]; /*<  Channel per neighbor (MHz)*/
 uint8_t radio_id; /*<  Radio ID (0-255)*/
 uint8_t neighbor_count; /*<  Number of active neighbors*/
 uint8_t hop_count_array[8]; /*<  Hop count per neighbor*/
} mavlink_silvus_link_status_t;

#define MAVLINK_MSG_ID_SILVUS_LINK_STATUS_LEN 154
#define MAVLINK_MSG_ID_SILVUS_LINK_STATUS_MIN_LEN 154
#define MAVLINK_MSG_ID_30010_LEN 154
#define MAVLINK_MSG_ID_30010_MIN_LEN 154

#define MAVLINK_MSG_ID_SILVUS_LINK_STATUS_CRC 210
#define MAVLINK_MSG_ID_30010_CRC 210

#define MAVLINK_MSG_SILVUS_LINK_STATUS_FIELD_SNR_DB_ARRAY_LEN 8
#define MAVLINK_MSG_SILVUS_LINK_STATUS_FIELD_PER_ARRAY_LEN 8
#define MAVLINK_MSG_SILVUS_LINK_STATUS_FIELD_RSSI_DBM_ARRAY_LEN 8
#define MAVLINK_MSG_SILVUS_LINK_STATUS_FIELD_ETX_ARRAY_LEN 8
#define MAVLINK_MSG_SILVUS_LINK_STATUS_FIELD_CHANNEL_MHZ_ARRAY_LEN 8
#define MAVLINK_MSG_SILVUS_LINK_STATUS_FIELD_HOP_COUNT_ARRAY_LEN 8

#if MAVLINK_COMMAND_24BIT
#define MAVLINK_MESSAGE_INFO_SILVUS_LINK_STATUS { \
    30010, \
    "SILVUS_LINK_STATUS", \
    12, \
    {  { "timestamp_ms", NULL, MAVLINK_TYPE_UINT32_T, 0, 0, offsetof(mavlink_silvus_link_status_t, timestamp_ms) }, \
         { "radio_id", NULL, MAVLINK_TYPE_UINT8_T, 0, 144, offsetof(mavlink_silvus_link_status_t, radio_id) }, \
         { "neighbor_count", NULL, MAVLINK_TYPE_UINT8_T, 0, 145, offsetof(mavlink_silvus_link_status_t, neighbor_count) }, \
         { "snr_db_array", NULL, MAVLINK_TYPE_FLOAT, 8, 4, offsetof(mavlink_silvus_link_status_t, snr_db_array) }, \
         { "per_array", NULL, MAVLINK_TYPE_FLOAT, 8, 36, offsetof(mavlink_silvus_link_status_t, per_array) }, \
         { "rssi_dbm_array", NULL, MAVLINK_TYPE_FLOAT, 8, 68, offsetof(mavlink_silvus_link_status_t, rssi_dbm_array) }, \
         { "etx_array", NULL, MAVLINK_TYPE_UINT16_T, 8, 112, offsetof(mavlink_silvus_link_status_t, etx_array) }, \
         { "hop_count_array", NULL, MAVLINK_TYPE_UINT8_T, 8, 146, offsetof(mavlink_silvus_link_status_t, hop_count_array) }, \
         { "channel_mhz_array", NULL, MAVLINK_TYPE_UINT16_T, 8, 128, offsetof(mavlink_silvus_link_status_t, channel_mhz_array) }, \
         { "cpu_usage", NULL, MAVLINK_TYPE_FLOAT, 0, 100, offsetof(mavlink_silvus_link_status_t, cpu_usage) }, \
         { "temperature_c", NULL, MAVLINK_TYPE_FLOAT, 0, 104, offsetof(mavlink_silvus_link_status_t, temperature_c) }, \
         { "uptime_sec", NULL, MAVLINK_TYPE_UINT32_T, 0, 108, offsetof(mavlink_silvus_link_status_t, uptime_sec) }, \
         } \
}
#else
#define MAVLINK_MESSAGE_INFO_SILVUS_LINK_STATUS { \
    "SILVUS_LINK_STATUS", \
    12, \
    {  { "timestamp_ms", NULL, MAVLINK_TYPE_UINT32_T, 0, 0, offsetof(mavlink_silvus_link_status_t, timestamp_ms) }, \
         { "radio_id", NULL, MAVLINK_TYPE_UINT8_T, 0, 144, offsetof(mavlink_silvus_link_status_t, radio_id) }, \
         { "neighbor_count", NULL, MAVLINK_TYPE_UINT8_T, 0, 145, offsetof(mavlink_silvus_link_status_t, neighbor_count) }, \
         { "snr_db_array", NULL, MAVLINK_TYPE_FLOAT, 8, 4, offsetof(mavlink_silvus_link_status_t, snr_db_array) }, \
         { "per_array", NULL, MAVLINK_TYPE_FLOAT, 8, 36, offsetof(mavlink_silvus_link_status_t, per_array) }, \
         { "rssi_dbm_array", NULL, MAVLINK_TYPE_FLOAT, 8, 68, offsetof(mavlink_silvus_link_status_t, rssi_dbm_array) }, \
         { "etx_array", NULL, MAVLINK_TYPE_UINT16_T, 8, 112, offsetof(mavlink_silvus_link_status_t, etx_array) }, \
         { "hop_count_array", NULL, MAVLINK_TYPE_UINT8_T, 8, 146, offsetof(mavlink_silvus_link_status_t, hop_count_array) }, \
         { "channel_mhz_array", NULL, MAVLINK_TYPE_UINT16_T, 8, 128, offsetof(mavlink_silvus_link_status_t, channel_mhz_array) }, \
         { "cpu_usage", NULL, MAVLINK_TYPE_FLOAT, 0, 100, offsetof(mavlink_silvus_link_status_t, cpu_usage) }, \
         { "temperature_c", NULL, MAVLINK_TYPE_FLOAT, 0, 104, offsetof(mavlink_silvus_link_status_t, temperature_c) }, \
         { "uptime_sec", NULL, MAVLINK_TYPE_UINT32_T, 0, 108, offsetof(mavlink_silvus_link_status_t, uptime_sec) }, \
         } \
}
#endif

/**
 * @brief Pack a silvus_link_status message
 * @param system_id ID of this system
 * @param component_id ID of this component (e.g. 200 for IMU)
 * @param msg The MAVLink message to compress the data into
 *
 * @param timestamp_ms  Timestamp in milliseconds since boot
 * @param radio_id  Radio ID (0-255)
 * @param neighbor_count  Number of active neighbors
 * @param snr_db_array  SNR per neighbor (dB)
 * @param per_array  Packet Error Rate per neighbor
 * @param rssi_dbm_array  RSSI per neighbor (dBm)
 * @param etx_array  ETX per neighbor (x100)
 * @param hop_count_array  Hop count per neighbor
 * @param channel_mhz_array  Channel per neighbor (MHz)
 * @param cpu_usage  CPU usage percentage
 * @param temperature_c  Temperature (Celsius)
 * @param uptime_sec  Uptime in seconds
 * @return length of the message in bytes (excluding serial stream start sign)
 */
static inline uint16_t mavlink_msg_silvus_link_status_pack(uint8_t system_id, uint8_t component_id, mavlink_message_t* msg,
                               uint32_t timestamp_ms, uint8_t radio_id, uint8_t neighbor_count, const float *snr_db_array, const float *per_array, const float *rssi_dbm_array, const uint16_t *etx_array, const uint8_t *hop_count_array, const uint16_t *channel_mhz_array, float cpu_usage, float temperature_c, uint32_t uptime_sec)
{
#if MAVLINK_NEED_BYTE_SWAP || !MAVLINK_ALIGNED_FIELDS
    char buf[MAVLINK_MSG_ID_SILVUS_LINK_STATUS_LEN];
    _mav_put_uint32_t(buf, 0, timestamp_ms);
    _mav_put_float(buf, 100, cpu_usage);
    _mav_put_float(buf, 104, temperature_c);
    _mav_put_uint32_t(buf, 108, uptime_sec);
    _mav_put_uint8_t(buf, 144, radio_id);
    _mav_put_uint8_t(buf, 145, neighbor_count);
    _mav_put_float_array(buf, 4, snr_db_array, 8);
    _mav_put_float_array(buf, 36, per_array, 8);
    _mav_put_float_array(buf, 68, rssi_dbm_array, 8);
    _mav_put_uint16_t_array(buf, 112, etx_array, 8);
    _mav_put_uint16_t_array(buf, 128, channel_mhz_array, 8);
    _mav_put_uint8_t_array(buf, 146, hop_count_array, 8);
        memcpy(_MAV_PAYLOAD_NON_CONST(msg), buf, MAVLINK_MSG_ID_SILVUS_LINK_STATUS_LEN);
#else
    mavlink_silvus_link_status_t packet;
    packet.timestamp_ms = timestamp_ms;
    packet.cpu_usage = cpu_usage;
    packet.temperature_c = temperature_c;
    packet.uptime_sec = uptime_sec;
    packet.radio_id = radio_id;
    packet.neighbor_count = neighbor_count;
    mav_array_memcpy(packet.snr_db_array, snr_db_array, sizeof(float)*8);
    mav_array_memcpy(packet.per_array, per_array, sizeof(float)*8);
    mav_array_memcpy(packet.rssi_dbm_array, rssi_dbm_array, sizeof(float)*8);
    mav_array_memcpy(packet.etx_array, etx_array, sizeof(uint16_t)*8);
    mav_array_memcpy(packet.channel_mhz_array, channel_mhz_array, sizeof(uint16_t)*8);
    mav_array_memcpy(packet.hop_count_array, hop_count_array, sizeof(uint8_t)*8);
        memcpy(_MAV_PAYLOAD_NON_CONST(msg), &packet, MAVLINK_MSG_ID_SILVUS_LINK_STATUS_LEN);
#endif

    msg->msgid = MAVLINK_MSG_ID_SILVUS_LINK_STATUS;
    return mavlink_finalize_message(msg, system_id, component_id, MAVLINK_MSG_ID_SILVUS_LINK_STATUS_MIN_LEN, MAVLINK_MSG_ID_SILVUS_LINK_STATUS_LEN, MAVLINK_MSG_ID_SILVUS_LINK_STATUS_CRC);
}

/**
 * @brief Pack a silvus_link_status message
 * @param system_id ID of this system
 * @param component_id ID of this component (e.g. 200 for IMU)
 * @param status MAVLink status structure
 * @param msg The MAVLink message to compress the data into
 *
 * @param timestamp_ms  Timestamp in milliseconds since boot
 * @param radio_id  Radio ID (0-255)
 * @param neighbor_count  Number of active neighbors
 * @param snr_db_array  SNR per neighbor (dB)
 * @param per_array  Packet Error Rate per neighbor
 * @param rssi_dbm_array  RSSI per neighbor (dBm)
 * @param etx_array  ETX per neighbor (x100)
 * @param hop_count_array  Hop count per neighbor
 * @param channel_mhz_array  Channel per neighbor (MHz)
 * @param cpu_usage  CPU usage percentage
 * @param temperature_c  Temperature (Celsius)
 * @param uptime_sec  Uptime in seconds
 * @return length of the message in bytes (excluding serial stream start sign)
 */
static inline uint16_t mavlink_msg_silvus_link_status_pack_status(uint8_t system_id, uint8_t component_id, mavlink_status_t *_status, mavlink_message_t* msg,
                               uint32_t timestamp_ms, uint8_t radio_id, uint8_t neighbor_count, const float *snr_db_array, const float *per_array, const float *rssi_dbm_array, const uint16_t *etx_array, const uint8_t *hop_count_array, const uint16_t *channel_mhz_array, float cpu_usage, float temperature_c, uint32_t uptime_sec)
{
#if MAVLINK_NEED_BYTE_SWAP || !MAVLINK_ALIGNED_FIELDS
    char buf[MAVLINK_MSG_ID_SILVUS_LINK_STATUS_LEN];
    _mav_put_uint32_t(buf, 0, timestamp_ms);
    _mav_put_float(buf, 100, cpu_usage);
    _mav_put_float(buf, 104, temperature_c);
    _mav_put_uint32_t(buf, 108, uptime_sec);
    _mav_put_uint8_t(buf, 144, radio_id);
    _mav_put_uint8_t(buf, 145, neighbor_count);
    _mav_put_float_array(buf, 4, snr_db_array, 8);
    _mav_put_float_array(buf, 36, per_array, 8);
    _mav_put_float_array(buf, 68, rssi_dbm_array, 8);
    _mav_put_uint16_t_array(buf, 112, etx_array, 8);
    _mav_put_uint16_t_array(buf, 128, channel_mhz_array, 8);
    _mav_put_uint8_t_array(buf, 146, hop_count_array, 8);
        memcpy(_MAV_PAYLOAD_NON_CONST(msg), buf, MAVLINK_MSG_ID_SILVUS_LINK_STATUS_LEN);
#else
    mavlink_silvus_link_status_t packet;
    packet.timestamp_ms = timestamp_ms;
    packet.cpu_usage = cpu_usage;
    packet.temperature_c = temperature_c;
    packet.uptime_sec = uptime_sec;
    packet.radio_id = radio_id;
    packet.neighbor_count = neighbor_count;
    mav_array_memcpy(packet.snr_db_array, snr_db_array, sizeof(float)*8);
    mav_array_memcpy(packet.per_array, per_array, sizeof(float)*8);
    mav_array_memcpy(packet.rssi_dbm_array, rssi_dbm_array, sizeof(float)*8);
    mav_array_memcpy(packet.etx_array, etx_array, sizeof(uint16_t)*8);
    mav_array_memcpy(packet.channel_mhz_array, channel_mhz_array, sizeof(uint16_t)*8);
    mav_array_memcpy(packet.hop_count_array, hop_count_array, sizeof(uint8_t)*8);
        memcpy(_MAV_PAYLOAD_NON_CONST(msg), &packet, MAVLINK_MSG_ID_SILVUS_LINK_STATUS_LEN);
#endif

    msg->msgid = MAVLINK_MSG_ID_SILVUS_LINK_STATUS;
#if MAVLINK_CRC_EXTRA
    return mavlink_finalize_message_buffer(msg, system_id, component_id, _status, MAVLINK_MSG_ID_SILVUS_LINK_STATUS_MIN_LEN, MAVLINK_MSG_ID_SILVUS_LINK_STATUS_LEN, MAVLINK_MSG_ID_SILVUS_LINK_STATUS_CRC);
#else
    return mavlink_finalize_message_buffer(msg, system_id, component_id, _status, MAVLINK_MSG_ID_SILVUS_LINK_STATUS_MIN_LEN, MAVLINK_MSG_ID_SILVUS_LINK_STATUS_LEN);
#endif
}

/**
 * @brief Pack a silvus_link_status message on a channel
 * @param system_id ID of this system
 * @param component_id ID of this component (e.g. 200 for IMU)
 * @param chan The MAVLink channel this message will be sent over
 * @param msg The MAVLink message to compress the data into
 * @param timestamp_ms  Timestamp in milliseconds since boot
 * @param radio_id  Radio ID (0-255)
 * @param neighbor_count  Number of active neighbors
 * @param snr_db_array  SNR per neighbor (dB)
 * @param per_array  Packet Error Rate per neighbor
 * @param rssi_dbm_array  RSSI per neighbor (dBm)
 * @param etx_array  ETX per neighbor (x100)
 * @param hop_count_array  Hop count per neighbor
 * @param channel_mhz_array  Channel per neighbor (MHz)
 * @param cpu_usage  CPU usage percentage
 * @param temperature_c  Temperature (Celsius)
 * @param uptime_sec  Uptime in seconds
 * @return length of the message in bytes (excluding serial stream start sign)
 */
static inline uint16_t mavlink_msg_silvus_link_status_pack_chan(uint8_t system_id, uint8_t component_id, uint8_t chan,
                               mavlink_message_t* msg,
                                   uint32_t timestamp_ms,uint8_t radio_id,uint8_t neighbor_count,const float *snr_db_array,const float *per_array,const float *rssi_dbm_array,const uint16_t *etx_array,const uint8_t *hop_count_array,const uint16_t *channel_mhz_array,float cpu_usage,float temperature_c,uint32_t uptime_sec)
{
#if MAVLINK_NEED_BYTE_SWAP || !MAVLINK_ALIGNED_FIELDS
    char buf[MAVLINK_MSG_ID_SILVUS_LINK_STATUS_LEN];
    _mav_put_uint32_t(buf, 0, timestamp_ms);
    _mav_put_float(buf, 100, cpu_usage);
    _mav_put_float(buf, 104, temperature_c);
    _mav_put_uint32_t(buf, 108, uptime_sec);
    _mav_put_uint8_t(buf, 144, radio_id);
    _mav_put_uint8_t(buf, 145, neighbor_count);
    _mav_put_float_array(buf, 4, snr_db_array, 8);
    _mav_put_float_array(buf, 36, per_array, 8);
    _mav_put_float_array(buf, 68, rssi_dbm_array, 8);
    _mav_put_uint16_t_array(buf, 112, etx_array, 8);
    _mav_put_uint16_t_array(buf, 128, channel_mhz_array, 8);
    _mav_put_uint8_t_array(buf, 146, hop_count_array, 8);
        memcpy(_MAV_PAYLOAD_NON_CONST(msg), buf, MAVLINK_MSG_ID_SILVUS_LINK_STATUS_LEN);
#else
    mavlink_silvus_link_status_t packet;
    packet.timestamp_ms = timestamp_ms;
    packet.cpu_usage = cpu_usage;
    packet.temperature_c = temperature_c;
    packet.uptime_sec = uptime_sec;
    packet.radio_id = radio_id;
    packet.neighbor_count = neighbor_count;
    mav_array_memcpy(packet.snr_db_array, snr_db_array, sizeof(float)*8);
    mav_array_memcpy(packet.per_array, per_array, sizeof(float)*8);
    mav_array_memcpy(packet.rssi_dbm_array, rssi_dbm_array, sizeof(float)*8);
    mav_array_memcpy(packet.etx_array, etx_array, sizeof(uint16_t)*8);
    mav_array_memcpy(packet.channel_mhz_array, channel_mhz_array, sizeof(uint16_t)*8);
    mav_array_memcpy(packet.hop_count_array, hop_count_array, sizeof(uint8_t)*8);
        memcpy(_MAV_PAYLOAD_NON_CONST(msg), &packet, MAVLINK_MSG_ID_SILVUS_LINK_STATUS_LEN);
#endif

    msg->msgid = MAVLINK_MSG_ID_SILVUS_LINK_STATUS;
    return mavlink_finalize_message_chan(msg, system_id, component_id, chan, MAVLINK_MSG_ID_SILVUS_LINK_STATUS_MIN_LEN, MAVLINK_MSG_ID_SILVUS_LINK_STATUS_LEN, MAVLINK_MSG_ID_SILVUS_LINK_STATUS_CRC);
}

/**
 * @brief Encode a silvus_link_status struct
 *
 * @param system_id ID of this system
 * @param component_id ID of this component (e.g. 200 for IMU)
 * @param msg The MAVLink message to compress the data into
 * @param silvus_link_status C-struct to read the message contents from
 */
static inline uint16_t mavlink_msg_silvus_link_status_encode(uint8_t system_id, uint8_t component_id, mavlink_message_t* msg, const mavlink_silvus_link_status_t* silvus_link_status)
{
    return mavlink_msg_silvus_link_status_pack(system_id, component_id, msg, silvus_link_status->timestamp_ms, silvus_link_status->radio_id, silvus_link_status->neighbor_count, silvus_link_status->snr_db_array, silvus_link_status->per_array, silvus_link_status->rssi_dbm_array, silvus_link_status->etx_array, silvus_link_status->hop_count_array, silvus_link_status->channel_mhz_array, silvus_link_status->cpu_usage, silvus_link_status->temperature_c, silvus_link_status->uptime_sec);
}

/**
 * @brief Encode a silvus_link_status struct on a channel
 *
 * @param system_id ID of this system
 * @param component_id ID of this component (e.g. 200 for IMU)
 * @param chan The MAVLink channel this message will be sent over
 * @param msg The MAVLink message to compress the data into
 * @param silvus_link_status C-struct to read the message contents from
 */
static inline uint16_t mavlink_msg_silvus_link_status_encode_chan(uint8_t system_id, uint8_t component_id, uint8_t chan, mavlink_message_t* msg, const mavlink_silvus_link_status_t* silvus_link_status)
{
    return mavlink_msg_silvus_link_status_pack_chan(system_id, component_id, chan, msg, silvus_link_status->timestamp_ms, silvus_link_status->radio_id, silvus_link_status->neighbor_count, silvus_link_status->snr_db_array, silvus_link_status->per_array, silvus_link_status->rssi_dbm_array, silvus_link_status->etx_array, silvus_link_status->hop_count_array, silvus_link_status->channel_mhz_array, silvus_link_status->cpu_usage, silvus_link_status->temperature_c, silvus_link_status->uptime_sec);
}

/**
 * @brief Encode a silvus_link_status struct with provided status structure
 *
 * @param system_id ID of this system
 * @param component_id ID of this component (e.g. 200 for IMU)
 * @param status MAVLink status structure
 * @param msg The MAVLink message to compress the data into
 * @param silvus_link_status C-struct to read the message contents from
 */
static inline uint16_t mavlink_msg_silvus_link_status_encode_status(uint8_t system_id, uint8_t component_id, mavlink_status_t* _status, mavlink_message_t* msg, const mavlink_silvus_link_status_t* silvus_link_status)
{
    return mavlink_msg_silvus_link_status_pack_status(system_id, component_id, _status, msg,  silvus_link_status->timestamp_ms, silvus_link_status->radio_id, silvus_link_status->neighbor_count, silvus_link_status->snr_db_array, silvus_link_status->per_array, silvus_link_status->rssi_dbm_array, silvus_link_status->etx_array, silvus_link_status->hop_count_array, silvus_link_status->channel_mhz_array, silvus_link_status->cpu_usage, silvus_link_status->temperature_c, silvus_link_status->uptime_sec);
}

/**
 * @brief Send a silvus_link_status message
 * @param chan MAVLink channel to send the message
 *
 * @param timestamp_ms  Timestamp in milliseconds since boot
 * @param radio_id  Radio ID (0-255)
 * @param neighbor_count  Number of active neighbors
 * @param snr_db_array  SNR per neighbor (dB)
 * @param per_array  Packet Error Rate per neighbor
 * @param rssi_dbm_array  RSSI per neighbor (dBm)
 * @param etx_array  ETX per neighbor (x100)
 * @param hop_count_array  Hop count per neighbor
 * @param channel_mhz_array  Channel per neighbor (MHz)
 * @param cpu_usage  CPU usage percentage
 * @param temperature_c  Temperature (Celsius)
 * @param uptime_sec  Uptime in seconds
 */
#ifdef MAVLINK_USE_CONVENIENCE_FUNCTIONS

static inline void mavlink_msg_silvus_link_status_send(mavlink_channel_t chan, uint32_t timestamp_ms, uint8_t radio_id, uint8_t neighbor_count, const float *snr_db_array, const float *per_array, const float *rssi_dbm_array, const uint16_t *etx_array, const uint8_t *hop_count_array, const uint16_t *channel_mhz_array, float cpu_usage, float temperature_c, uint32_t uptime_sec)
{
#if MAVLINK_NEED_BYTE_SWAP || !MAVLINK_ALIGNED_FIELDS
    char buf[MAVLINK_MSG_ID_SILVUS_LINK_STATUS_LEN];
    _mav_put_uint32_t(buf, 0, timestamp_ms);
    _mav_put_float(buf, 100, cpu_usage);
    _mav_put_float(buf, 104, temperature_c);
    _mav_put_uint32_t(buf, 108, uptime_sec);
    _mav_put_uint8_t(buf, 144, radio_id);
    _mav_put_uint8_t(buf, 145, neighbor_count);
    _mav_put_float_array(buf, 4, snr_db_array, 8);
    _mav_put_float_array(buf, 36, per_array, 8);
    _mav_put_float_array(buf, 68, rssi_dbm_array, 8);
    _mav_put_uint16_t_array(buf, 112, etx_array, 8);
    _mav_put_uint16_t_array(buf, 128, channel_mhz_array, 8);
    _mav_put_uint8_t_array(buf, 146, hop_count_array, 8);
    _mav_finalize_message_chan_send(chan, MAVLINK_MSG_ID_SILVUS_LINK_STATUS, buf, MAVLINK_MSG_ID_SILVUS_LINK_STATUS_MIN_LEN, MAVLINK_MSG_ID_SILVUS_LINK_STATUS_LEN, MAVLINK_MSG_ID_SILVUS_LINK_STATUS_CRC);
#else
    mavlink_silvus_link_status_t packet;
    packet.timestamp_ms = timestamp_ms;
    packet.cpu_usage = cpu_usage;
    packet.temperature_c = temperature_c;
    packet.uptime_sec = uptime_sec;
    packet.radio_id = radio_id;
    packet.neighbor_count = neighbor_count;
    mav_array_memcpy(packet.snr_db_array, snr_db_array, sizeof(float)*8);
    mav_array_memcpy(packet.per_array, per_array, sizeof(float)*8);
    mav_array_memcpy(packet.rssi_dbm_array, rssi_dbm_array, sizeof(float)*8);
    mav_array_memcpy(packet.etx_array, etx_array, sizeof(uint16_t)*8);
    mav_array_memcpy(packet.channel_mhz_array, channel_mhz_array, sizeof(uint16_t)*8);
    mav_array_memcpy(packet.hop_count_array, hop_count_array, sizeof(uint8_t)*8);
    _mav_finalize_message_chan_send(chan, MAVLINK_MSG_ID_SILVUS_LINK_STATUS, (const char *)&packet, MAVLINK_MSG_ID_SILVUS_LINK_STATUS_MIN_LEN, MAVLINK_MSG_ID_SILVUS_LINK_STATUS_LEN, MAVLINK_MSG_ID_SILVUS_LINK_STATUS_CRC);
#endif
}

/**
 * @brief Send a silvus_link_status message
 * @param chan MAVLink channel to send the message
 * @param struct The MAVLink struct to serialize
 */
static inline void mavlink_msg_silvus_link_status_send_struct(mavlink_channel_t chan, const mavlink_silvus_link_status_t* silvus_link_status)
{
#if MAVLINK_NEED_BYTE_SWAP || !MAVLINK_ALIGNED_FIELDS
    mavlink_msg_silvus_link_status_send(chan, silvus_link_status->timestamp_ms, silvus_link_status->radio_id, silvus_link_status->neighbor_count, silvus_link_status->snr_db_array, silvus_link_status->per_array, silvus_link_status->rssi_dbm_array, silvus_link_status->etx_array, silvus_link_status->hop_count_array, silvus_link_status->channel_mhz_array, silvus_link_status->cpu_usage, silvus_link_status->temperature_c, silvus_link_status->uptime_sec);
#else
    _mav_finalize_message_chan_send(chan, MAVLINK_MSG_ID_SILVUS_LINK_STATUS, (const char *)silvus_link_status, MAVLINK_MSG_ID_SILVUS_LINK_STATUS_MIN_LEN, MAVLINK_MSG_ID_SILVUS_LINK_STATUS_LEN, MAVLINK_MSG_ID_SILVUS_LINK_STATUS_CRC);
#endif
}

#if MAVLINK_MSG_ID_SILVUS_LINK_STATUS_LEN <= MAVLINK_MAX_PAYLOAD_LEN
/*
  This variant of _send() can be used to save stack space by reusing
  memory from the receive buffer.  The caller provides a
  mavlink_message_t which is the size of a full mavlink message. This
  is usually the receive buffer for the channel, and allows a reply to an
  incoming message with minimum stack space usage.
 */
static inline void mavlink_msg_silvus_link_status_send_buf(mavlink_message_t *msgbuf, mavlink_channel_t chan,  uint32_t timestamp_ms, uint8_t radio_id, uint8_t neighbor_count, const float *snr_db_array, const float *per_array, const float *rssi_dbm_array, const uint16_t *etx_array, const uint8_t *hop_count_array, const uint16_t *channel_mhz_array, float cpu_usage, float temperature_c, uint32_t uptime_sec)
{
#if MAVLINK_NEED_BYTE_SWAP || !MAVLINK_ALIGNED_FIELDS
    char *buf = (char *)msgbuf;
    _mav_put_uint32_t(buf, 0, timestamp_ms);
    _mav_put_float(buf, 100, cpu_usage);
    _mav_put_float(buf, 104, temperature_c);
    _mav_put_uint32_t(buf, 108, uptime_sec);
    _mav_put_uint8_t(buf, 144, radio_id);
    _mav_put_uint8_t(buf, 145, neighbor_count);
    _mav_put_float_array(buf, 4, snr_db_array, 8);
    _mav_put_float_array(buf, 36, per_array, 8);
    _mav_put_float_array(buf, 68, rssi_dbm_array, 8);
    _mav_put_uint16_t_array(buf, 112, etx_array, 8);
    _mav_put_uint16_t_array(buf, 128, channel_mhz_array, 8);
    _mav_put_uint8_t_array(buf, 146, hop_count_array, 8);
    _mav_finalize_message_chan_send(chan, MAVLINK_MSG_ID_SILVUS_LINK_STATUS, buf, MAVLINK_MSG_ID_SILVUS_LINK_STATUS_MIN_LEN, MAVLINK_MSG_ID_SILVUS_LINK_STATUS_LEN, MAVLINK_MSG_ID_SILVUS_LINK_STATUS_CRC);
#else
    mavlink_silvus_link_status_t *packet = (mavlink_silvus_link_status_t *)msgbuf;
    packet->timestamp_ms = timestamp_ms;
    packet->cpu_usage = cpu_usage;
    packet->temperature_c = temperature_c;
    packet->uptime_sec = uptime_sec;
    packet->radio_id = radio_id;
    packet->neighbor_count = neighbor_count;
    mav_array_memcpy(packet->snr_db_array, snr_db_array, sizeof(float)*8);
    mav_array_memcpy(packet->per_array, per_array, sizeof(float)*8);
    mav_array_memcpy(packet->rssi_dbm_array, rssi_dbm_array, sizeof(float)*8);
    mav_array_memcpy(packet->etx_array, etx_array, sizeof(uint16_t)*8);
    mav_array_memcpy(packet->channel_mhz_array, channel_mhz_array, sizeof(uint16_t)*8);
    mav_array_memcpy(packet->hop_count_array, hop_count_array, sizeof(uint8_t)*8);
    _mav_finalize_message_chan_send(chan, MAVLINK_MSG_ID_SILVUS_LINK_STATUS, (const char *)packet, MAVLINK_MSG_ID_SILVUS_LINK_STATUS_MIN_LEN, MAVLINK_MSG_ID_SILVUS_LINK_STATUS_LEN, MAVLINK_MSG_ID_SILVUS_LINK_STATUS_CRC);
#endif
}
#endif

#endif

// MESSAGE SILVUS_LINK_STATUS UNPACKING


/**
 * @brief Get field timestamp_ms from silvus_link_status message
 *
 * @return  Timestamp in milliseconds since boot
 */
static inline uint32_t mavlink_msg_silvus_link_status_get_timestamp_ms(const mavlink_message_t* msg)
{
    return _MAV_RETURN_uint32_t(msg,  0);
}

/**
 * @brief Get field radio_id from silvus_link_status message
 *
 * @return  Radio ID (0-255)
 */
static inline uint8_t mavlink_msg_silvus_link_status_get_radio_id(const mavlink_message_t* msg)
{
    return _MAV_RETURN_uint8_t(msg,  144);
}

/**
 * @brief Get field neighbor_count from silvus_link_status message
 *
 * @return  Number of active neighbors
 */
static inline uint8_t mavlink_msg_silvus_link_status_get_neighbor_count(const mavlink_message_t* msg)
{
    return _MAV_RETURN_uint8_t(msg,  145);
}

/**
 * @brief Get field snr_db_array from silvus_link_status message
 *
 * @return  SNR per neighbor (dB)
 */
static inline uint16_t mavlink_msg_silvus_link_status_get_snr_db_array(const mavlink_message_t* msg, float *snr_db_array)
{
    return _MAV_RETURN_float_array(msg, snr_db_array, 8,  4);
}

/**
 * @brief Get field per_array from silvus_link_status message
 *
 * @return  Packet Error Rate per neighbor
 */
static inline uint16_t mavlink_msg_silvus_link_status_get_per_array(const mavlink_message_t* msg, float *per_array)
{
    return _MAV_RETURN_float_array(msg, per_array, 8,  36);
}

/**
 * @brief Get field rssi_dbm_array from silvus_link_status message
 *
 * @return  RSSI per neighbor (dBm)
 */
static inline uint16_t mavlink_msg_silvus_link_status_get_rssi_dbm_array(const mavlink_message_t* msg, float *rssi_dbm_array)
{
    return _MAV_RETURN_float_array(msg, rssi_dbm_array, 8,  68);
}

/**
 * @brief Get field etx_array from silvus_link_status message
 *
 * @return  ETX per neighbor (x100)
 */
static inline uint16_t mavlink_msg_silvus_link_status_get_etx_array(const mavlink_message_t* msg, uint16_t *etx_array)
{
    return _MAV_RETURN_uint16_t_array(msg, etx_array, 8,  112);
}

/**
 * @brief Get field hop_count_array from silvus_link_status message
 *
 * @return  Hop count per neighbor
 */
static inline uint16_t mavlink_msg_silvus_link_status_get_hop_count_array(const mavlink_message_t* msg, uint8_t *hop_count_array)
{
    return _MAV_RETURN_uint8_t_array(msg, hop_count_array, 8,  146);
}

/**
 * @brief Get field channel_mhz_array from silvus_link_status message
 *
 * @return  Channel per neighbor (MHz)
 */
static inline uint16_t mavlink_msg_silvus_link_status_get_channel_mhz_array(const mavlink_message_t* msg, uint16_t *channel_mhz_array)
{
    return _MAV_RETURN_uint16_t_array(msg, channel_mhz_array, 8,  128);
}

/**
 * @brief Get field cpu_usage from silvus_link_status message
 *
 * @return  CPU usage percentage
 */
static inline float mavlink_msg_silvus_link_status_get_cpu_usage(const mavlink_message_t* msg)
{
    return _MAV_RETURN_float(msg,  100);
}

/**
 * @brief Get field temperature_c from silvus_link_status message
 *
 * @return  Temperature (Celsius)
 */
static inline float mavlink_msg_silvus_link_status_get_temperature_c(const mavlink_message_t* msg)
{
    return _MAV_RETURN_float(msg,  104);
}

/**
 * @brief Get field uptime_sec from silvus_link_status message
 *
 * @return  Uptime in seconds
 */
static inline uint32_t mavlink_msg_silvus_link_status_get_uptime_sec(const mavlink_message_t* msg)
{
    return _MAV_RETURN_uint32_t(msg,  108);
}

/**
 * @brief Decode a silvus_link_status message into a struct
 *
 * @param msg The message to decode
 * @param silvus_link_status C-struct to decode the message contents into
 */
static inline void mavlink_msg_silvus_link_status_decode(const mavlink_message_t* msg, mavlink_silvus_link_status_t* silvus_link_status)
{
#if MAVLINK_NEED_BYTE_SWAP || !MAVLINK_ALIGNED_FIELDS
    silvus_link_status->timestamp_ms = mavlink_msg_silvus_link_status_get_timestamp_ms(msg);
    mavlink_msg_silvus_link_status_get_snr_db_array(msg, silvus_link_status->snr_db_array);
    mavlink_msg_silvus_link_status_get_per_array(msg, silvus_link_status->per_array);
    mavlink_msg_silvus_link_status_get_rssi_dbm_array(msg, silvus_link_status->rssi_dbm_array);
    silvus_link_status->cpu_usage = mavlink_msg_silvus_link_status_get_cpu_usage(msg);
    silvus_link_status->temperature_c = mavlink_msg_silvus_link_status_get_temperature_c(msg);
    silvus_link_status->uptime_sec = mavlink_msg_silvus_link_status_get_uptime_sec(msg);
    mavlink_msg_silvus_link_status_get_etx_array(msg, silvus_link_status->etx_array);
    mavlink_msg_silvus_link_status_get_channel_mhz_array(msg, silvus_link_status->channel_mhz_array);
    silvus_link_status->radio_id = mavlink_msg_silvus_link_status_get_radio_id(msg);
    silvus_link_status->neighbor_count = mavlink_msg_silvus_link_status_get_neighbor_count(msg);
    mavlink_msg_silvus_link_status_get_hop_count_array(msg, silvus_link_status->hop_count_array);
#else
        uint8_t len = msg->len < MAVLINK_MSG_ID_SILVUS_LINK_STATUS_LEN? msg->len : MAVLINK_MSG_ID_SILVUS_LINK_STATUS_LEN;
        memset(silvus_link_status, 0, MAVLINK_MSG_ID_SILVUS_LINK_STATUS_LEN);
    memcpy(silvus_link_status, _MAV_PAYLOAD(msg), len);
#endif
}
