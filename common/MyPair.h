#ifndef MY_PAIR_H
#define MY_PAIR_H

template<typename K, typename V>
struct MyPair {
    K first;
    V second;
    MyPair(const K& k, const V& v) : first(k), second(v) {}
    MyPair() : first(), second() {}
    MyPair(const K& k, V&& v) : first(k), second(std::move(v)) {}
};

#endif