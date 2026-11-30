// MESSAGE SILVUS_CHANNEL_CMD support class

#pragma once

namespace mavlink {
namespace voice_control {
namespace msg {

/**
 * @brief SILVUS_CHANNEL_CMD message
 *
 * Silvus channel change command from GCS to drone
 */
struct SILVUS_CHANNEL_CMD : mavlink::Message {
    static constexpr msgid_t MSG_ID = 30012;
    static constexpr size_t LENGTH = 18;
    static constexpr size_t MIN_LENGTH = 18;
    static constexpr uint8_t CRC_EXTRA = 129;
    static constexpr auto NAME = "SILVUS_CHANNEL_CMD";


    uint32_t timestamp_ms; /*<  Timestamp in milliseconds since boot */
    uint8_t target_radio_id; /*<  Target radio ID (0=broadcast all) */
    uint16_t channel_mhz; /*<  Channel frequency (MHz) */
    uint8_t bandwidth_mhz; /*<  Bandwidth (MHz) */
    uint8_t tx_power_dbm; /*<  TX power (dBm) */
    uint8_t priority; /*<  Priority: 0=normal, 1=high, 2=emergency */
    uint32_t valid_from_ms; /*<  Valid from timestamp (ms) */
    uint32_t valid_until_ms; /*<  Valid until timestamp (ms, 0=indefinite) */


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
        ss << "  target_radio_id: " << +target_radio_id << std::endl;
        ss << "  channel_mhz: " << channel_mhz << std::endl;
        ss << "  bandwidth_mhz: " << +bandwidth_mhz << std::endl;
        ss << "  tx_power_dbm: " << +tx_power_dbm << std::endl;
        ss << "  priority: " << +priority << std::endl;
        ss << "  valid_from_ms: " << valid_from_ms << std::endl;
        ss << "  valid_until_ms: " << valid_until_ms << std::endl;

        return ss.str();
    }

    inline void serialize(mavlink::MsgMap &map) const override
    {
        map.reset(MSG_ID, LENGTH);

        map << timestamp_ms;                  // offset: 0
        map << valid_from_ms;                 // offset: 4
        map << valid_until_ms;                // offset: 8
        map << channel_mhz;                   // offset: 12
        map << target_radio_id;               // offset: 14
        map << bandwidth_mhz;                 // offset: 15
        map << tx_power_dbm;                  // offset: 16
        map << priority;                      // offset: 17
    }

    inline void deserialize(mavlink::MsgMap &map) override
    {
        map >> timestamp_ms;                  // offset: 0
        map >> valid_from_ms;                 // offset: 4
        map >> valid_until_ms;                // offset: 8
        map >> channel_mhz;                   // offset: 12
        map >> target_radio_id;               // offset: 14
        map >> bandwidth_mhz;                 // offset: 15
        map >> tx_power_dbm;                  // offset: 16
        map >> priority;                      // offset: 17
    }
};

} // namespace msg
} // namespace voice_control
} // namespace mavlink
