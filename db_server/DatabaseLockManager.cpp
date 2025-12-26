#include "DatabaseLockManager.h"
#include <iostream>
#include <thread>

DatabaseLockManager::DatabaseLockManager() : databaseMutexes_(16) {}

bool DatabaseLockManager::acquireLock(const std::string& databaseName, std::chrono::milliseconds timeout) {
    if (databaseName.empty()) {
        std::cerr << "Error: Database name cannot be empty for lock acquisition" << std::endl;
        return false;
    }
    
    std::mutex* dbMutex = getOrCreateMutex(databaseName);
    
    if (!dbMutex) {
        std::cerr << "Error: Failed to get or create mutex for database: " << databaseName << std::endl;
        return false;
    }
    
    if (timeout == std::chrono::milliseconds::zero()) {
        dbMutex->lock();
        return true;
    }
    
    auto start = std::chrono::steady_clock::now();
    int attempts = 0;
    
    while (std::chrono::steady_clock::now() - start < timeout) {
        if (dbMutex->try_lock()) {
            return true;
        }
        
        attempts++;
        std::this_thread::sleep_for(std::chrono::milliseconds(1));
        
        if (attempts % 1000 == 0) {
            auto elapsed = std::chrono::duration_cast<std::chrono::milliseconds>(
                std::chrono::steady_clock::now() - start);
            std::cerr << "Warning: Lock acquisition for database '" << databaseName << "' taking longer than expected (" << elapsed.count() << "ms elapsed, " << attempts << " attempts)" << std::endl;
        }
    }
    
    std::cerr << "Error: Lock acquisition timeout for database '" << databaseName << "' after " << timeout.count() << "ms (" << attempts << " attempts)" << std::endl;
    return false;
}

void DatabaseLockManager::releaseLock(const std::string& databaseName) {
    if (databaseName.empty()) {
        std::cerr << "Error: Database name cannot be empty for lock release" << std::endl;
        return;
    }
    
    std::lock_guard<std::mutex> lock(managerMutex_);
    
    auto* mutexPtr = databaseMutexes_.get(databaseName);
    if (mutexPtr != nullptr) {
        try {
            (*mutexPtr)->unlock();
        } catch (const std::system_error& e) {
            std::cerr << "Error: Failed to unlock mutex for database '" << databaseName << "': " << e.what() << std::endl;
        }
    } else {
        std::cerr << "Warning: Attempted to release lock for unknown database: " << databaseName << std::endl;
    }
}

std::mutex* DatabaseLockManager::getOrCreateMutex(const std::string& databaseName) {
    std::lock_guard<std::mutex> lock(managerMutex_);
    
    auto* mutexPtr = databaseMutexes_.get(databaseName);
    if (mutexPtr == nullptr) {
        try {
            auto newMutex = std::make_unique<std::mutex>();
            std::mutex* rawPtr = newMutex.get();
            databaseMutexes_.put(databaseName, std::move(newMutex));
            return rawPtr;
        } catch (const std::bad_alloc& e) {
            std::cerr << "Error: Failed to allocate mutex for database '" << databaseName << "': " << e.what() << std::endl;
            return nullptr;
        } catch (const std::exception& e) {
            std::cerr << "Error: Unexpected error creating mutex for database '" << databaseName << "': " << e.what() << std::endl;
            return nullptr;
        }
    }
    
    return mutexPtr->get();
}