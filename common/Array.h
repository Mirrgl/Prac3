#ifndef ARRAY_H
#define ARRAY_H
#include <stdexcept>
#include <functional>
#include <filesystem>
#include <string>
#include <utility>
using namespace std;

template <typename Type>
struct ArNode {
    Type data;
};

template <typename Type>
class Array {
private:
    ArNode<Type>* head;
    size_t len;
    size_t size;

    void extendArray() {
        size_t newSize = this->size * 2;
        ArNode<Type>* newHead = new ArNode<Type>[newSize];
        for (size_t i = 0; i < this->len; i++) {
            newHead[i].data = std::move(this->head[i].data);
        }
        delete[] this->head;
        this->head = newHead;
        this->size = newSize;
    }

public:
    Array() : len(0)
            , size(1) {
        this->head = new ArNode<Type>[1];
    }

    Array(size_t size) : len(0)
                       , size(size) {
        if (size < 1) {
            this->head = new ArNode<Type>[1];
            this->size = 1;
        }
        else {
        this->head = new ArNode<Type>[size];
        }
    }

    Array(const string& inputString) : len(0)
                                     , size(inputString.size() + 1) {
        if (size < 1) {
            throw runtime_error("Невозможно создать массив нулевого размера");
        }
        this->head = new ArNode<Type>[size];
        for (char c : inputString) {
            addElementEnd(static_cast<Type>(c));
        }
    }

    // Copy constructor
    Array(const Array& other) : len(other.len), size(other.size) {
        this->head = new ArNode<Type>[size];
        for (size_t i = 0; i < len; i++) {
            this->head[i].data = other.head[i].data;
        }
    }

    // Copy assignment operator
    Array& operator=(const Array& other) {
        if (this != &other) {
            delete[] this->head;
            this->len = other.len;
            this->size = other.size;
            this->head = new ArNode<Type>[size];
            for (size_t i = 0; i < len; i++) {
                this->head[i].data = other.head[i].data;
            }
        }
        return *this;
    }

    // Move constructor
    Array(Array&& other) noexcept : head(other.head), len(other.len), size(other.size) {
        other.head = nullptr;
        other.len = 0;
        other.size = 0;
    }

    // Move assignment operator
    Array& operator=(Array&& other) noexcept {
        if (this != &other) {
            delete[] this->head;
            this->head = other.head;
            this->len = other.len;
            this->size = other.size;
            other.head = nullptr;
            other.len = 0;
            other.size = 0;
        }
        return *this;
    }

    ~Array() {
        delete[] this->head;
        this->head = nullptr;
        this->len = 0;
        this->size = 0;
    }

    const Type& getElement(size_t index) const {
        if (index >= this->len) {
            throw range_error("Выход за пределы массива");
        }
        return this->head[index].data;
    }

    Type& getElement(size_t index) {
        if (index >= this->len) {
            throw range_error("Выход за пределы массива");
        }
        return this->head[index].data;
    }

    void setElement(const Type& key, size_t index) {
        if (index >= this->len) {
            throw range_error("Выход за пределы массива");
        }
        this->head[index].data = key;
    }

    void setElement(Type&& key, size_t index) {
        if (index >= this->len) {
            throw range_error("Выход за пределы массива");
        }
        this->head[index].data = std::move(key);
    }


    void deleteElement(size_t index) {
        if (index >= this->len) {
            throw range_error("Выход за пределы массива");
        }
        for (size_t i = index; i < this->len - 1; i++) {
            this->head[i].data = std::move(this->head[i + 1].data);
        }
        this->len -= 1;
    }

    void addElementAtIndex(const Type& key, size_t index) {
        if (index < 0 || index > this->len) {
            throw range_error("Выход за пределы массива");
        }
        if (this->len >= this->size) {
             extendArray();
        }
        for (size_t i = this->len; i > index; i--) {
            this->head[i].data = std::move(this->head[i - 1].data);
        }
        this->head[index].data = key;
        this->len += 1;
    }

    void addElementAtIndex(Type&& key, size_t index) {
        if (index > this->len) {
            throw range_error("Выход за пределы массива");
        }
        if (this->len >= this->size) {
             extendArray();
        }
        for (size_t i = this->len; i > index; i--) {
            this->head[i].data = std::move(this->head[i - 1].data);
        }
        this->head[index].data = std::move(key);
        this->len += 1;
    }


    void addElementEnd(const Type& key) {
        if (this->len >= this->size) {
             extendArray();
        }
        this->head[this->len].data = key;
        this->len += 1;
    }

    void addElementEnd(Type&& key) {
        if (this->len >= this->size) {
             extendArray();
        }
        this->head[this->len].data = std::move(key);
        this->len += 1;
    }

    size_t getLength() const { return this->len; }

    ArNode<Type>* getHead() { return this->head; }

    size_t getSize() const { return this->size; }

    int isInArray(const Type& key) const {
        for (size_t i = 0; i < this->len; i++) {
            if (this->head[i].data == key) {
                return i;
            }
        }
        return -1;
    }

    void sort(const std::function<bool(const filesystem::path&, const filesystem::path&)>& comp) {
        if (len <= 1) return;

        for (size_t i = 0; i < len - 1; ++i) {
            bool swapped = false;
            for (size_t j = 0; j < len - i - 1; ++j) {
                if (!comp(head[j].data, head[j+1].data)) {
                    std::swap(head[j].data, head[j+1].data);
                    swapped = true;
                }
            }
            if (!swapped) break;
        }
    }

    class Iterator {
        private:
            ArNode<Type>* ptr_;

        public:
            Iterator(ArNode<Type>* p) : ptr_(p) {}

            Type& operator*() { return ptr_->data; }

            const Type& operator*() const { return ptr_->data; }

            Iterator& operator++() {
                ++ptr_;
                return *this;
            }

            bool operator!=(const Iterator& other) const { return ptr_ != other.ptr_; }
    };

    class ConstIterator {
        private:
            const ArNode<Type>* ptr_;

        public:
            ConstIterator(const ArNode<Type>* p) : ptr_(p) {}

            const Type& operator*() const { return ptr_->data; }

            ConstIterator& operator++() {
                ++ptr_;
                return *this;
            }

            bool operator!=(const ConstIterator& other) const { return ptr_ != other.ptr_; }
    };

    Iterator begin() { return Iterator(head); }

    Iterator end() { return Iterator(head + len); }

    ConstIterator begin() const { return ConstIterator(head); }

    ConstIterator end() const { return ConstIterator(head + len); }

    Type& operator[](size_t i) { return this->getElement(i); } 
};


#endif