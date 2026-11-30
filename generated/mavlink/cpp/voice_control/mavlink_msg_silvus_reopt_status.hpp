// MESSAGE SILVUS_REOPT_STATUS support class

#pragma once

namespace mavlink {
namespace voice_control {
namespace msg {

/**
 * @brief SILVUS_REOPT_STATUS message
 *
 * Silvus reoptimization status from drone to GCS
 */
struct SILVUS_REOPT_STATUS : mavlink::Message {
    static constexpr msgid_t MSG_ID = 30011;
    static constexpr size_t LENGTH = 54;
    static constexpr size_t MIN_LENGTH = 54;
    static constexpr uint8_t CRC_EXTRA = 107;
    static constexpr auto NAME = "SILVUS_REOPT_STATUS";


    uint32_t timestamp_ms; /*<  Timestamp in milliseconds since boot */
    uint16_t cycle_id; /*<  Reoptimization cycle ID */
    uint8_t status; /*<  0=SUCCESS, 1=ROLLED_BACK, 2=DEGRADED, 3=FAILED */
    uint8_t trigger_type; /*<  0=PER_HIGH, 1=SNR_LOW, 2=ETX_HIGH, 3=HOP_INCREASE, 4=LINK_LOST, 5=MANUAL, 6=PERIODIC */
    uint8_t trigger_source_id; /*<  Trigger source radio ID */
    float prev_objective; /*<  Previous objective value */
    float new_objective; /*<  New objective value */
    uint32_t solve_time_ms; /*<  Solve time in milliseconds */
    uint8_t freq_changes_count; /*<  Number of frequency changes */
    std::array<uint16_t, 8> old_freq_mhz; /*<  Old frequencies (MHz) */
    std::array<uint16_t, 8> new_freq_mhz; /*<  New frequencies (MHz) */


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
        ss << "  cycle_id: " << cycle_id << std::endl;
        ss << "  status: " << +status << std::endl;
        ss << "  trigger_type: " << +trigger_type << std::endl;
        ss << "  trigger_source_id: " << +trigger_source_id << std::endl;
        ss << "  prev_objective: " << prev_objective << std::endl;
        ss << "  new_objective: " << new_objective << std::endl;
        ss << "  solve_time_ms: " << solve_time_ms << std::endl;
        ss << "  freq_changes_count: " << +freq_changes_count << std::endl;
        ss << "  old_freq_mhz: [" << to_string(old_freq_mhz) << "]" << std::endl;
        ss << "  new_freq_mhz: [" << to_string(new_freq_mhz) << "]" << std::endl;

        return ss.str();
    }

    inline void serialize(mavlink::MsgMap &map) const override
    {
        map.reset(MSG_ID, LENGTH);

        map << timestamp_ms;                  // offset: 0
        map << prev_objective;                // offset: 4
        map << new_objective;                 // offset: 8
        map << solve_time_ms;                 // offset: 12
        map << cycle_id;                      // offset: 16
        map << old_freq_mhz;                  // offset: 18
        map << new_freq_mhz;                  // offset: 34
        map << status;                        // offset: 50
        map << trigger_type;                  // offset: 51
        map << trigger_source_id;             // offset: 52
        map << freq_changes_count;            // offset: 53
    }

    inline void deserialize(mavlink::MsgMap &map) override
    {
        map >> timestamp_ms;                  // offset: 0
        map >> prev_objective;                // offset: 4
        map >> new_objective;                 // offset: 8
        map >> solve_time_ms;                 // offset: 12
        map >> cycle_id;                      // offset: 16
        map >> old_freq_mhz;                  // offset: 18
        map >> new_freq_mhz;                  // offset: 34
        map >> status;                        // offset: 50
        map >> trigger_type;                  // offset: 51
        map >> trigger_source_id;             // offset: 52
        map >> freq_changes_count;            // offset: 53
    }
};

} // namespace msg
} // namespace voice_control
} // namespace mavlink
