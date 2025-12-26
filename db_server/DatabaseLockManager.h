#ifndef DATABASELOCKMANAGER_H
#define DATABASELOCKMANAGER_H

#include <string>
#include <mutex>
#include <memory>
#include <chrono>
#include "../common/ChainMap.h"

class DatabaseLockManager {
public:
    DatabaseLockManager();
    ~DatabaseLockManager() = default;
    
    bool acquireLock(const std::string& databaseName, std::chrono::milliseconds timeout);
    void releaseLock(const std::string& databaseName);
    
private:
    ChainMap<std::string, std::unique_ptr<std::mutex>> databaseMutexes_;
    std::mutex managerMutex_;
    
    std::mutex* getOrCreateMutex(const std::string& databaseName);
};

#endif