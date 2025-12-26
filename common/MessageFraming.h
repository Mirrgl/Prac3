#ifndef MESSAGEFRAMING_H
#define MESSAGEFRAMING_H

#include <string>
#include <cstdint>

class MessageFraming {
public:
    static std::string frameMessage(const std::string& message);
    static std::string extractMessage(const std::string& framedData, size_t& bytesConsumed);
    static bool hasCompleteMessage(const std::string& buffer);
    
private:
    static const uint32_t MAX_MESSAGE_SIZE = 1024 * 1024; // 1MB limit
    static uint32_t networkToHost(uint32_t networkValue);
    static uint32_t hostToNetwork(uint32_t hostValue);
};

#endif