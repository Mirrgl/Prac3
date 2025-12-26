#include "DocumentDB.h"
#include "Collection.h"
#include <fstream>
#include <iostream>
#include "../common/json.hpp"

DocumentDB::DocumentDB() : tuplesLimit_(0)
                         , collections_(INITIAL_COLLECTION_MAP_CAPACITY) {}

DocumentDB::~DocumentDB() = default;

bool DocumentDB::loadSchema(const std::string& schemaFilePath) {
    std::ifstream file(schemaFilePath);
    if (!file.is_open()) {
        std::cerr << "Ошибка: Не удалось открыть схему: " << schemaFilePath << std::endl;
        return false;
    }

    nlohmann::json schemaJson;
    try {
        file >> schemaJson;
    } catch (const nlohmann::json::parse_error& e) {
        std::cerr << "Ошибка парсинга JSON: " << e.what() << std::endl;
        return false;
    }

    if (!schemaJson.contains("name") || !schemaJson.contains("tuples_limit") || !schemaJson.contains("structure")) {
        std::cerr << "Ошибка: В схеме нет нужных полей." << std::endl;
        return false;
    }

    schemaName_ = schemaJson["name"];
    tuplesLimit_ = static_cast<size_t>(schemaJson["tuples_limit"]);
    basePath_ = schemaName_;

    for (auto& [name, collectionSchema] : schemaJson["structure"].items()) {
        auto collection = std::make_unique<Collection>(name, basePath_, tuplesLimit_, collectionSchema);
        collections_.put(name, std::move(collection));
    }

    return true;
}

bool DocumentDB::initializeSchema() {
    if (schemaName_.empty()) {
        std::cerr << "Ошибка: Имя схемы не загружено." << std::endl;
        return false;
    }

    if (!std::filesystem::exists(basePath_)) {
        if (!std::filesystem::create_directories(basePath_)) {
            std::cerr << "Ошибка: Не удалось создать директорию схемы: " << basePath_ << std::endl;
            return false;
        }
    }

    auto allCollections = collections_.getAllItems();
    for (size_t i = 0; i < allCollections.getLength(); ++i) {
        const auto& [name, collection_ptr] = allCollections.getElement(i);
        if (!collection_ptr->get()->initialize()) {
            std::cerr << "Ошибка: Не удалось инициализировать коллекцию: " << name << std::endl;
            return false;
        }
    }

    return true;
}

Collection* DocumentDB::getCollection(const std::string& collectionName) {
    auto* collectionUptr = collections_.get(collectionName);
    if (collectionUptr) {
        return collectionUptr->get();
    }
    return nullptr;
}