#include "Collection.h"

Collection::Collection(const std::string& name, const std::filesystem::path& basePath, size_t tuplesLimit, const nlohmann::json& collectionSchema)
    : name_(name)
    , collectionPath_(basePath / name)
    , tuplesLimit_(tuplesLimit)
    , currentDataFile_("1.json")
    , currentFileLineCount_(0)
    , collectionSchema_(collectionSchema)
    , existingIdValues_(INITIAL_ID_SET_CAPACITY) {}

bool Collection::initialize() {
    if (!std::filesystem::exists(collectionPath_)) {
        if (!std::filesystem::create_directories(collectionPath_)) {
            std::cerr << "Ошибка: Невозможно создать директорию: " << collectionPath_ << std::endl;
            return false;
        }
        std::ofstream firstFile(collectionPath_ / currentDataFile_);
        if (!firstFile.is_open()) {
            std::cerr << "Ошибка: Невозможно создать файл: " << (collectionPath_ / currentDataFile_) << std::endl;
            return false;
        }
        firstFile << "[]\n";
        firstFile.close();
        return true;
    }

    Array<std::filesystem::path> files(10);
    for (const auto& entry : std::filesystem::directory_iterator(collectionPath_)) {
        if (entry.is_regular_file() && entry.path().extension() == ".json") {
            files.addElementEnd(entry.path());
        }
    }

    if (files.getLength() > 0) {
        files.sort([](const std::filesystem::path& a, const std::filesystem::path& b) {
            std::string aStem = a.stem().string();
            std::string bStem = b.stem().string();
            try {
                int aNum = std::stoi(aStem);
                int bNum = std::stoi(bStem);
                return aNum < bNum;
            } catch (...) {
                return aStem < bStem;
            }
        });

        for (size_t i = 0; i < files.getLength(); ++i) {
            const auto& filePath = files.getElement(i);
            std::ifstream file(filePath);
            std::stringstream buffer;
            buffer << file.rdbuf();
            std::string contentStr = buffer.str();
            if (contentStr.empty()) contentStr = "[]";

            try {
                nlohmann::json fileArray = nlohmann::json::parse(contentStr);
                if (!fileArray.is_array()) {
                    std::cerr << "Предупреждение: Файл " << filePath << " не содержит JSON. Пропуск." << std::endl;
                    continue;
                }
                size_t lineCount = fileArray.size();

                for (auto& innerDoc : fileArray) {
                    if (innerDoc.contains("_id")) {
                        long long idVal = innerDoc["_id"].get<long long>();
                        if (existingIdValues_.isContain(idVal)) {
                             std::cerr << "Предупреждение: Дупликат _id '" << idVal << "' найден в файле " << filePath << std::endl;
                        } else {
                             existingIdValues_.add(idVal);
                        }
                    } else {
                        std::cerr << "Предупреждение: Документ в файле " << filePath << " не содержит '_id'." << std::endl;
                    }
                }

                if (i == files.getLength() - 1) {
                    currentFileLineCount_ = lineCount;
                    currentDataFile_ = filePath.filename().string();
                }
            } catch (const nlohmann::json::parse_error& e) {
                std::cerr << "Предупреждение: Пропуск неправильного JSON в файле " << filePath << ": " << e.what() << std::endl;
                continue;
            }
        }
    }

    return true;
}

std::filesystem::path Collection::getNextDataFilePath() {
    std::string currentStem = std::filesystem::path(currentDataFile_).stem().string();
    int currentNum = 1;
    try {
        currentNum = std::stoi(currentStem);
    } catch (...) {
        currentNum = 1;
    }
    int nextNum = currentNum + 1;
    return collectionPath_ / (std::to_string(nextNum) + ".json");
}

long long Collection::generateIdValue() {
    static std::random_device rd;
    static std::mt19937_64 gen(rd());
    static std::uniform_int_distribution<long long> dis(1, LLONG_MAX);

    long long idVal = dis(gen);
    return idVal;
}

bool Collection::insert(const nlohmann::json& doc) {
    nlohmann::json innerDocToInsert = doc;

    long long idVal = generateIdValue();
    while (existingIdValues_.isContain(idVal)) {
        idVal = generateIdValue();
    }

    innerDocToInsert["_id"] = idVal;

    if (!validateInnerDocStructure(innerDocToInsert)) {
        std::cerr << "Ошибка: Вставка не удалась. Документ не соответствует схеме коллекции." << std::endl;
        return false;
    }

    if (currentFileLineCount_ >= tuplesLimit_) {
        currentDataFile_ = getNextDataFilePath().filename().string();
        currentFileLineCount_ = 0;
    }

    nlohmann::json fileArray;
    std::ifstream fileRead(collectionPath_ / currentDataFile_);
    if (fileRead.is_open()) {
        try {
            fileRead >> fileArray;
            if (!fileArray.is_array()) {
                std::cerr << "Ошибка: Файл " << (collectionPath_ / currentDataFile_) << " не содержит JSON-массив." << std::endl;
                return false;
            }
        } catch (const nlohmann::json::parse_error& e) {
            std::cerr << "Ошибка: Не удалось разобрать JSON файл " << (collectionPath_ / currentDataFile_) << ": " << e.what() << std::endl;
            return false;
        }
        fileRead.close();
    } else {
        fileArray = nlohmann::json::array();
    }

    fileArray.push_back(innerDocToInsert);

    std::ofstream fileWrite(collectionPath_ / currentDataFile_);
    if (!fileWrite.is_open()) {
        std::cerr << "Ошибка: Невозможно открыть файл для записи: " << (collectionPath_ / currentDataFile_) << std::endl;
        return false;
    }
    fileWrite << fileArray.dump(4);
    fileWrite.close();

    currentFileLineCount_++;
    existingIdValues_.add(idVal);

    return true;
}

bool Collection::insertMany(const Array<nlohmann::json>& docs) {
    for (size_t i = 0; i < docs.getLength(); ++i) {
        nlohmann::json innerDocToCheck = docs.getElement(i);

        if (!validateInnerDocStructure(innerDocToCheck)) {
            std::cerr << "Ошибка: Вставка не удалась. документ " << i << " не соответствует схеме коллекции." << std::endl;
            return false;
        }
    }

    for (size_t i = 0; i < docs.getLength(); ++i) {
        if (!insert(docs.getElement(i))) {
            std::cerr << "Ошибка: Вставка не удалась в документ " << i << std::endl;
            return false;
        }
    }
    return true;
}

Array<nlohmann::json> Collection::find(const nlohmann::json& filter, const nlohmann::json& projection, const nlohmann::json& sort, size_t limit) {
    Array<nlohmann::json> results(10);
    Array<std::filesystem::path> files;
    for (const auto& entry : std::filesystem::directory_iterator(collectionPath_)) {
        if (entry.is_regular_file() && entry.path().extension() == ".json") {
            files.addElementEnd(entry.path());
        }
    }
    files.sort([](const std::filesystem::path& a, const std::filesystem::path& b) {
        std::string aStem = a.stem().string();
        std::string bStem = b.stem().string();
        try {
            int aNum = std::stoi(aStem);
            int bNum = std::stoi(bStem);
            return aNum < bNum;
        } catch (...) {
            return aStem < bStem;
        }
    });

    for (const auto& filePath : files) {
        std::ifstream file(filePath);
        nlohmann::json fileArray;
        try {
            file >> fileArray;
            if (!fileArray.is_array()) {
                std::cerr << "Предупреждение: Пропуск файла " << filePath << ", так как он не содержит JSON-массив." << std::endl;
                continue;
            }
        } catch (const nlohmann::json::parse_error& e) {
            std::cerr << "Предупреждение: Пропуск недействительного JSON в файле " << filePath << ": " << e.what() << std::endl;
            continue;
        }

        for (auto& innerDoc : fileArray) {
            if (matchesFilter(innerDoc, filter)) {
                nlohmann::json projectedDoc = applyProjection(innerDoc, projection);
                results.addElementEnd(projectedDoc);
                if (limit > 0 && static_cast<size_t>(results.getLength()) >= limit) {
                    break;
                }
            }
        }
        if (limit > 0 && results.getSize() >= limit) {
            break;
        }
    }

    if (!sort.empty()) {
        auto sortFieldIt = sort.begin();
        std::string sortField = sortFieldIt.key();

        std::cerr << "Предупреждение: Сортировка не реализована для результатов Array." << std::endl;
    }

    return results;
}

nlohmann::json Collection::findOne(const nlohmann::json& filter) {
    Array<std::filesystem::path> files;
    for (const auto& entry : std::filesystem::directory_iterator(collectionPath_)) {
        if (entry.is_regular_file() && entry.path().extension() == ".json") {
            files.addElementEnd(entry.path());
        }
    }
    files.sort([](const std::filesystem::path& a, const std::filesystem::path& b) {
        std::string aStem = a.stem().string();
        std::string bStem = b.stem().string();
        try {
            int aNum = std::stoi(aStem);
            int bNum = std::stoi(bStem);
            return aNum < bNum;
        } catch (...) {
            return aStem < bStem;
        }
    });

    for (const auto& filePath : files) {
        std::ifstream file(filePath);
        nlohmann::json fileArray;
        try {
            file >> fileArray;
            if (!fileArray.is_array()) {
                std::cerr << "Предупреждение: Пропуск файла " << filePath << ", так как он не содержит JSON-массив." << std::endl;
                continue;
            }
        } catch (const nlohmann::json::parse_error& e) {
            std::cerr << "Предупреждение: Пропуск недействительного JSON в файле " << filePath << ": " << e.what() << std::endl;
            continue;
        }

        for (auto& innerDoc : fileArray) {
            if (matchesFilter(innerDoc, filter)) {
                 return innerDoc;
            }
        }
    }
    return nlohmann::json();
}

bool Collection::matchesFilter(const nlohmann::json& innerDoc, const nlohmann::json& filter) {
    if (filter.empty()) return true;

    for (auto& [filterKey, filterValue] : filter.items()) {
        if (filterKey == "$and") {
            for (const auto& subFilter : filterValue) {
                if (!matchesFilter(innerDoc, subFilter)) {
                    return false;
                }
            }
            continue;
        }
        if (filterKey == "$or") {
            bool anyMatch = false;
            for (const auto& subFilter : filterValue) {
                if (matchesFilter(innerDoc, subFilter)) {
                    anyMatch = true;
                    break;
                }
            }
            if (!anyMatch) return false;
            continue;
        }
        if (filterKey == "$not") {
            if (matchesFilter(innerDoc, filterValue)) {
                return false;
            }
            continue;
        }

        auto docIt = innerDoc.find(filterKey);
        if (docIt == innerDoc.end()) {
            return false;
        }

        if (filterValue.is_object() && filterValue.contains("$eq")) {
            if (!compareValues(*docIt, filterValue["$eq"], "$eq")) return false;
        } else if (filterValue.is_object() && filterValue.contains("$ne")) {
            if (!compareValues(*docIt, filterValue["$ne"], "$ne")) return false;
        } else if (filterValue.is_object() && filterValue.contains("$gt")) {
            if (!compareValues(*docIt, filterValue["$gt"], "$gt")) return false;
        } else if (filterValue.is_object() && filterValue.contains("$lt")) {
            if (!compareValues(*docIt, filterValue["$lt"], "$lt")) return false;
        } else if (filterValue.is_object() && filterValue.contains("$gte")) {
            if (!compareValues(*docIt, filterValue["$gte"], "$gte")) return false;
        } else if (filterValue.is_object() && filterValue.contains("$lte")) {
            if (!compareValues(*docIt, filterValue["$lte"], "$lte")) return false;
        } else if (filterValue.is_object() && filterValue.contains("$in")) {
            bool inList = false;
            for (const auto& val : filterValue["$in"]) {
                if (compareValues(*docIt, val, "$eq")) {
                    inList = true;
                    break;
                }
            }
            if (!inList) return false;
        } else {
            if (!compareValues(*docIt, filterValue, "$eq")) { 
                return false;
            }
        }
    }
    return true;
}

nlohmann::json Collection::applyProjection(const nlohmann::json& innerDoc, const nlohmann::json& projection) {
    if (projection.empty()) return innerDoc;

    nlohmann::json result = nlohmann::json::object();
    for (auto& [projKey, projValue] : projection.items()) {
        if (projValue == 1) {
            auto docIt = innerDoc.find(projKey);
            if (docIt != innerDoc.end()) {
                result[projKey] = *docIt;
            }
        }
    }
    return result;
}

void Collection::applyUpdate(nlohmann::json& innerDoc, const nlohmann::json& updateDoc) {
    for (auto& [op, opArgs] : updateDoc.items()) {
        if (op == "$set") {
            for (auto& [key, value] : opArgs.items()) {
                if (key == "_id") {
                    std::cerr << "Предупреждение: Попытка обновить поле '_id', что не разрешено." << std::endl;
                    continue;
                }
                auto schemaIt = collectionSchema_.find(key);
                if (schemaIt != collectionSchema_.end()) {
                    if (schemaIt->is_string()) {
                        if (validateType(value, schemaIt->get<std::string>())) {
                            innerDoc[key] = value;
                        } else {
                            std::cerr << "Предупреждение: Пропущено обновление '" << key << "' из-за несоответствия типа." << std::endl;
                        }
                    } else if (schemaIt->is_object()) {
                        if (value.is_object() && validateInnerDocStructure(value, *schemaIt)) {
                            innerDoc[key] = value;
                        } else {
                            std::cerr << "Предупреждение: Пропущено обновление '" << key << "' из-за несоответствия типа." << std::endl;
                        }
                    }
                } else {
                    std::cerr << "Предупреждение: Пропущено обновление '" << key << "' так как оно не определено в схеме коллекции." << std::endl;
                }
            }
        } else if (op == "$inc") {
            for (auto& [key, incrementJson] : opArgs.items()) {
                if (key == "_id") {
                    std::cerr << "Предупреждение: Попытка инкрементировать поле '_id', что не разрешено." << std::endl;
                    continue;
                }
                auto schemaIt = collectionSchema_.find(key);
                if (schemaIt == collectionSchema_.end()) {
                    std::cerr << "Предупреждение: Пропущен инкремент '" << key << "' так как он не определён в схеме коллекции." << std::endl;
                    continue;
                }
                if (schemaIt->get<std::string>() != "int") {
                    std::cerr << "Предупреждение: Пропущен инкремент '" << key << "' так как он не является типом 'int' в схеме коллекции." << std::endl;
                    continue;
                }

                auto it = innerDoc.find(key);
                if (it != innerDoc.end() && it->is_number()) {
                    auto currentValue = it->get<long long>();
                    long long incrementValue = incrementJson.get<long long>();
                    long long newValue = currentValue + incrementValue;
                    if (validateType(newValue, "int")) {
                        innerDoc[key] = newValue;
                    } else {
                        std::cerr << "Предупреждение: Пропущен инкремент '" << key << "' из-за несоответствия типа после вычисления." << std::endl;
                    }
                } else if (it == innerDoc.end()) {
                    long long incrementValue = incrementJson.get<long long>();
                    innerDoc[key] = incrementValue;
                }
            }
        } else if (op == "$push") {
            for (auto& [key, value] : opArgs.items()) {
                if (key == "_id") {
                    std::cerr << "Предупреждение: Попытка добавить элемент в поле '_id', что не разрешено." << std::endl;
                    continue;
                }
                auto schemaIt = collectionSchema_.find(key);
                if (schemaIt == collectionSchema_.end()) {
                    std::cerr << "Предупреждение: Пропущено добавление в '" << key << "' так как оно не определено в схеме коллекции." << std::endl;
                    continue;
                }
                if (!schemaIt->is_string()) {
                    std::cerr << "Предупреждение: Пропущено добавление в '" << key << "' так как его тип в схеме не является простым типом (тип элемента массива)." << std::endl;
                    continue;
                }

                auto it = innerDoc.find(key);
                if (it != innerDoc.end() && it->is_array()) {
                    if (validateType(value, schemaIt->get<std::string>())) {
                        it->push_back(value);
                    } else {
                        std::cerr << "Предупреждение: Пропущено добавление в '" << key << "' из-за несоответствия типа." << std::endl;
                    }
                } else {
                    if (validateType(value, schemaIt->get<std::string>())) {
                        innerDoc[key] = nlohmann::json::array({value});
                    } else {
                        std::cerr << "Предупреждение: Пропущено добавление в несуществующее поле '" << key << "' из-за несоответствия типа." << std::endl;
                    }
                }
            }
        }
    }
}

bool Collection::compareValues(const nlohmann::json& val1, const nlohmann::json& val2, const std::string& op) {
    if (op == "$eq") return val1 == val2;
    if (op == "$ne") return val1 != val2;
    if (op == "$gt")  return val1 > val2;
    if (op == "$lt")  return val1 < val2;
    if (op == "$gte") return val1 >= val2;
    if (op == "$lte") return val1 <= val2;
    return false;
}

bool Collection::validateInnerDocStructure(const nlohmann::json& innerDoc) {
    for (auto& [key, value] : innerDoc.items()) {
        if (key == "_id") continue;

        auto schemaIt = collectionSchema_.find(key);
        if (schemaIt == collectionSchema_.end()) {
            std::cerr << "Поле '" << key << "' не определено в схеме коллекции." << std::endl;
            return false;
        }

        if (schemaIt->is_string()) {
            if (!validateType(value, schemaIt->get<std::string>())) {
                std::cerr << "Поле '" << key << "' имеет неправильный тип." << std::endl;
                return false;
            }
        } else if (schemaIt->is_object()) {
            if (!value.is_object()) {
                std::cerr << "Поле '" << key << "' ожидается как объект." << std::endl;
                return false;
            }
            if (!validateInnerDocStructure(value, *schemaIt)) {
                 return false;
            }
        }
    }
    return true;
}

bool Collection::validateInnerDocStructure(const nlohmann::json& innerDoc, const nlohmann::json& schemaPart) {
    for (auto& [key, expectedSchemaValue] : schemaPart.items()) {
        auto docIt = innerDoc.find(key);
        if (docIt == innerDoc.end()) {
            continue;
        }

        if (expectedSchemaValue.is_string()) {
            if (!Collection::validateType(*docIt, expectedSchemaValue.get<std::string>())) {
                return false;
            }
        } else if (expectedSchemaValue.is_object()) {
            if (!docIt->is_object()) {
                return false;
            }
            if (!validateInnerDocStructure(*docIt, expectedSchemaValue)) {
                return false;
            }
        }
    }
    return true;
}

bool Collection::validateType(const nlohmann::json& value, const std::string& expectedType) {
    if (expectedType == "str") {
        return value.is_string();
    } else if (expectedType == "int") {
        return value.is_number_integer();
    } else if (expectedType == "time_stamp") {
        if (!value.is_string()) return false;
        std::string timeStr = value.get<std::string>();
        if (timeStr.length() < 19 || timeStr[10] != 'T') return false;
        return true;
    }
    return false;
}

bool Collection::update(const nlohmann::json& filter, const nlohmann::json& updateDoc, bool multi) {
    Array<std::filesystem::path> files;
    for (const auto& entry : std::filesystem::directory_iterator(collectionPath_)) {
        if (entry.is_regular_file() && entry.path().extension() == ".json") {
            files.addElementEnd(entry.path());
        }
    }

    files.sort([](const std::filesystem::path& a, const std::filesystem::path& b) {
        std::string aStem = a.stem().string();
        std::string bStem = b.stem().string();
        try {
            int aNum = std::stoi(aStem);
            int bNum = std::stoi(bStem);
            return aNum < bNum;
        } catch (...) {
            return aStem < bStem;
        }
    });

    bool updated_any = false;
    for (const auto& filePath : files) {
        std::ifstream fileRead(filePath);
        nlohmann::json fileArray;
        try {
            fileRead >> fileArray;
            if (!fileArray.is_array()) {
                std::cerr << "Предупреждение: Пропуск файла " << filePath << ", так как он не содержит JSON Array." << std::endl;
                continue;
            }
        } catch (const nlohmann::json::parse_error& e) {
            std::cerr << "Предупреждение: Пропуск некорректного JSON в файле " << filePath << ": " << e.what() << std::endl;
            continue;
        }
        fileRead.close();

        bool fileUpdated = false;
        for (auto& innerDoc : fileArray) {
            if (matchesFilter(innerDoc, filter)) {
                applyUpdate(innerDoc, updateDoc);
                updated_any = true;
                fileUpdated = true;
                if (!multi) break;
            }
        }

        if (fileUpdated) {
            std::ofstream fileWrite(filePath);
            if (!fileWrite.is_open()) {
                std::cerr << "Ошибка: Не удается открыть файл для записи во время обновления: " << filePath << std::endl;
                return false;
            }
            fileWrite << fileArray.dump(4);
            fileWrite.close();
        }

        if (!multi && updated_any) break;
    }

    return updated_any;
}

bool Collection::updateOne(const nlohmann::json& filter, const nlohmann::json& updateDoc) {
    return update(filter, updateDoc, false);
}

bool Collection::updateMany(const nlohmann::json& filter, const nlohmann::json& updateDoc) {
    return update(filter, updateDoc, true);
}

bool Collection::deleteOne(const nlohmann::json& filter) {
    Array<std::filesystem::path> files;
    for (const auto& entry : std::filesystem::directory_iterator(collectionPath_)) {
        if (entry.is_regular_file() && entry.path().extension() == ".json") {
            files.addElementEnd(entry.path());
        }
    }

    files.sort([](const std::filesystem::path& a, const std::filesystem::path& b) {
        std::string aStem = a.stem().string();
        std::string bStem = b.stem().string();
        try {
            int aNum = std::stoi(aStem);
            int bNum = std::stoi(bStem);
            return aNum < bNum;
        } catch (...) {
            return aStem < bStem;
        }
    });

    bool deleted = false;
    for (auto& filePath : files) {
        std::ifstream fileRead(filePath);
        nlohmann::json fileArray;
        try {
            fileRead >> fileArray;
            if (!fileArray.is_array()) {
                std::cerr << "Предупреждение: Пропуск файла " << filePath << ", так как он не содержит JSON Array." << std::endl;
                continue;
            }
        } catch (const nlohmann::json::parse_error& e) {
            std::cerr << "Предупреждение: Пропуск недопустимого JSON в файле " << filePath << ": " << e.what() << std::endl;
            continue;
        }
        fileRead.close();

        for (auto innerDocIt = fileArray.begin(); innerDocIt != fileArray.end(); ++innerDocIt) {
            if (matchesFilter(*innerDocIt, filter)) {
                long long deletedIdVal = innerDocIt->at("_id").get<long long>();
                fileArray.erase(innerDocIt);
                existingIdValues_.erase(deletedIdVal);
                deleted = true;
                break;
            }
        }

        if (deleted) {
            std::ofstream fileWrite(filePath);
            if (!fileWrite.is_open()) {
                std::cerr << "Ошибка: Не удается открыть файл для записи во время удаления: " << filePath << std::endl;
                return false;
            }
            fileWrite << fileArray.dump(4);
            fileWrite.close();
            break;
        }
    }

    return deleted;
}

bool Collection::deleteMany(const nlohmann::json& filter) {
    Array<std::filesystem::path> files;
    for (const auto& entry : std::filesystem::directory_iterator(collectionPath_)) {
        if (entry.is_regular_file() && entry.path().extension() == ".json") {
            files.addElementEnd(entry.path());
        }
    }

    files.sort([](const std::filesystem::path& a, const std::filesystem::path& b) {
        std::string aStem = a.stem().string();
        std::string bStem = b.stem().string();
        try {
            int aNum = std::stoi(aStem);
            int bNum = std::stoi(bStem);
            return aNum < bNum;
        } catch (...) {
            return aStem < bStem;
        }
    });

    bool deleted_any = false;
    for (const auto& filePath : files) {
        std::ifstream fileRead(filePath);
        nlohmann::json fileArray;
        try {
            fileRead >> fileArray;
            if (!fileArray.is_array()) {
                std::cerr << "Предупреждение: Пропуск файла " << filePath << ", так как он не содержит JSON Array." << std::endl;
                continue;
            }
        } catch (const nlohmann::json::parse_error& e) {
            std::cerr << "Предупреждение: Пропуск недопустимого JSON в файле " << filePath << ": " << e.what() << std::endl;
            continue;
        }
        fileRead.close();

        bool file_deleted = false;
        for (auto innerDocIt = fileArray.begin(); innerDocIt != fileArray.end();) {
            if (matchesFilter(*innerDocIt, filter)) {
                long long deletedIdVal = innerDocIt->at("_id").get<long long>();
                innerDocIt = fileArray.erase(innerDocIt);
                existingIdValues_.erase(deletedIdVal);
                deleted_any = true;
                file_deleted = true;
            } else {
                ++innerDocIt;
            }
        }

        if (file_deleted) {
            std::ofstream fileWrite(filePath);
            if (!fileWrite.is_open()) {
                std::cerr << "Error: Cannot open file for writing during delete: " << filePath << std::endl;
                return false;
            }
            fileWrite << fileArray.dump(4);
            fileWrite.close();
        }
    }

    return deleted_any;
}