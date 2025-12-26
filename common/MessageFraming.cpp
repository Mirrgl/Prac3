#include "MessageFraming.h"
#include <arpa/inet.h>
#include <stdexcept>
#include <iostream>
#include <cstring>

std::string MessageFraming::frameMessage(const std::string& message) {
    if (message.size() > MAX_MESSAGE_SIZE) {
        throw std::runtime_error("Message size exceeds maximum allowed size");
    }
    
    uint32_t messageLength = static_cast<uint32_t>(message.size());
    uint32_t networkLength = hostToNetwork(messageLength);
    
    std::string framedMessage;
    framedMessage.resize(sizeof(uint32_t) + message.size());
    
    std::memcpy(&framedMessage[0], &networkLength, sizeof(uint32_t));
    
    std::memcpy(&framedMessage[sizeof(uint32_t)], message.c_str(), message.size());
    
    return framedMessage;
}

std::string MessageFraming::extractMessage(const std::string& framedData, size_t& bytesConsumed) {
    bytesConsumed = 0;
    
    if (framedData.size() < sizeof(uint32_t)) {
        return "";
    }
    
    uint32_t networkLength;
    std::memcpy(&networkLength, framedData.c_str(), sizeof(uint32_t));
    uint32_t messageLength = networkToHost(networkLength);
    
    if (messageLength > MAX_MESSAGE_SIZE) {
        throw std::runtime_error("Message length exceeds maximum allowed size");
    }
    
    size_t totalFrameSize = sizeof(uint32_t) + messageLength;
    if (framedData.size() < totalFrameSize) {
        return "";
    }
    
    bytesConsumed = totalFrameSize;
    return framedData.substr(sizeof(uint32_t), messageLength);
}

bool MessageFraming::hasCompleteMessage(const std::string& buffer) {
    if (buffer.size() < sizeof(uint32_t)) {
        return false;
    }
    
    uint32_t networkLength;
    std::memcpy(&networkLength, buffer.c_str(), sizeof(uint32_t));
    uint32_t messageLength = networkToHost(networkLength);
    
    if (messageLength > MAX_MESSAGE_SIZE) {
        return false;
    }
    
    return buffer.size() >= sizeof(uint32_t) + messageLength;
}

uint32_t MessageFraming::networkToHost(uint32_t networkValue) {
    return ntohl(networkValue);
}

uint32_t MessageFraming::hostToNetwork(uint32_t hostValue) {
    return htonl(hostValue);
}