// MESSAGE SILVUS_LINK_STATUS support class

#pragma once

namespace mavlink {
namespace voice_control {
namespace msg {

/**
 * @brief SILVUS_LINK_STATUS message
 *
 * Silvus radio link status from drone to GCS
 */
struct SILVUS_LINK_STATUS : mavlink::Message {
    static constexpr msgid_t MSG_ID = 30010;
    static constexpr size_t LENGTH = 154;
    static constexpr size_t MIN_LENGTH = 154;
    static constexpr uint8_t CRC_EXTRA = 210;
    static constexpr auto NAME = "SILVUS_LINK_STATUS";


    uint32_t timestamp_ms; /*<  Timestamp in milliseconds since boot */
    uint8_t radio_id; /*<  Radio ID (0-255) */
    uint8_t neighbor_count; /*<  Number of active neighbors */
    std::array<float, 8> snr_db_array; /*<  SNR per neighbor (dB) */
    std::array<float, 8> per_array; /*<  Packet Error Rate per neighbor */
    std::array<float, 8> rssi_dbm_array; /*<  RSSI per neighbor (dBm) */
    std::array<uint16_t, 8> etx_array; /*<  ETX per neighbor (x100) */
    std::array<uint8_t, 8> hop_count_array; /*<  Hop count per neighbor */
    std::array<uint16_t, 8> channel_mhz_array; /*<  Channel per neighbor (MHz) */
    float cpu_usage; /*<  CPU usage percentage */
    float temperature_c; /*<  Temperature (Celsius) */
    uint32_t uptime_sec; /*<  Uptime in seconds */


    inline std::string get_name(void) const override
    {
            return NAME;
    }

    inline Info get_message_info(void) const override
    {
            return { MSG_ID, LENGTH, MIN_LENGTH, CRC_EXTRA };
    }

    inline std::string to_yaml(void) const override
    {
        std::stringstream ss;

        ss << NAME << ":" << std::endl;
        ss << "  timestamp_ms: " << timestamp_ms << std::endl;
        ss << "  radio_id: " << +radio_id << std::endl;
        ss << "  neighbor_count: " << +neighbor_count << std::endl;
        ss << "  snr_db_array: [" << to_string(snr_db_array) << "]" << std::endl;
        ss << "  per_array: [" << to_string(per_array) << "]" << std::endl;
        ss << "  rssi_dbm_array: [" << to_string(rssi_dbm_array) << "]" << std::endl;
        ss << "  etx_array: [" << to_string(etx_array) << "]" << std::endl;
        ss << "  hop_count_array: [" << to_string(hop_count_array) << "]" << std::endl;
        ss << "  channel_mhz_array: [" << to_string(channel_mhz_array) << "]" << std::endl;
        ss << "  cpu_usage: " << cpu_usage << std::endl;
        ss << "  temperature_c: " << temperature_c << std::endl;
        ss << "  uptime_sec: " << uptime_sec << std::endl;

        return ss.str();
    }

    inline void serialize(mavlink::MsgMap &map) const override
    {
        map.reset(MSG_ID, LENGTH);

        map << timestamp_ms;                  // offset: 0
        map << snr_db_array;                  // offset: 4
        map << per_array;                     // offset: 36
        map << rssi_dbm_array;                // offset: 68
        map << cpu_usage;                     // offset: 100
        map << temperature_c;                 // offset: 104
        map << uptime_sec;                    // offset: 108
        map << etx_array;                     // offset: 112
        map << channel_mhz_array;             // offset: 128
        map << radio_id;                      // offset: 144
        map << neighbor_count;                // offset: 145
        map << hop_count_array;               // offset: 146
    }

    inline void deserialize(mavlink::MsgMap &map) override
    {
        map >> timestamp_ms;                  // offset: 0
        map >> snr_db_array;                  // offset: 4
        map >> per_array;                     // offset: 36
        map >> rssi_dbm_array;                // offset: 68
        map >> cpu_usage;                     // offset: 100
        map >> temperature_c;                 // offset: 104
        map >> uptime_sec;                    // offset: 108
        map >> etx_array;                     // offset: 112
        map >> channel_mhz_array;             // offset: 128
        map >> radio_id;                      // offset: 144
        map >> neighbor_count;                // offset: 145
        map >> hop_count_array;               // offset: 146
    }
};

} // namespace msg
} // namespace voice_control
} // namespace mavlink
