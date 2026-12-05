"""A single device (network node) and its local protocol logic."""
import math


def is_addressed_directly_to(packet, device):
    """True if the packet is addressed to the device itself or to its group.

    Such packets are handled only by the direct delivery stage (stage 3); spraying and the optimization
    phase never touch them, even if stage 3 failed to deliver them.
    """
    if packet.is_recipient_group:
        return packet.recipient_address == device.group_address
    return packet.recipient_address == device.address


def last_met_ratio(buffer, size, address, use_buffer_occupancy):
    """Share of the address in a last-met buffer (last_met_devices / last_met_groups).

    The denominator is the buffer size or, with use_buffer_occupancy, the number of filled entries.
    Returns 0.0 for an empty buffer.
    """
    denominator = size - buffer.count(None) if use_buffer_occupancy else size
    if denominator == 0:
        return 0.0
    return buffer.count(address) / denominator


class Device:
    def __init__(self,
                 address,
                 group_address,
                 speed,  # m/s
                 available_memory,  # bytes (the input file gives kilobytes, see Simulation.add_devices_from_file)
                 battery_capacity,  # uAh
                 radio_off_power_consumption,  # uAh per second
                 sending_power_consumption,  # uAh per second
                 receiving_power_consumption,  # uAh per second
                 radio_range,  # m
                 scan_interval,  # ms
                 scan_duration,  # ms
                 advertising_interval,  # ms
                 route_points,
                 packets,
                 transfer_speed,  # bytes/ms
                 vertex_index=0,
                 edge_position=0,
                 last_met_devices_size=250,
                 last_met_groups_size=500,
                 received_register_size=250,
                 low_priority_tokens_threshold=2,
                 single_advertising_consumption=0.2,  # uAh per single advertisement
                 loses_energy=True,  # whether the battery can run out (see has_run_out_of_energy)
                 ):
        self.address = address
        self.group_address = group_address
        self.speed = speed
        self.available_memory = available_memory
        self.battery_capacity = battery_capacity
        self.radio_off_power_consumption = radio_off_power_consumption
        self.sending_power_consumption = sending_power_consumption
        self.receiving_power_consumption = receiving_power_consumption
        self.scan_interval = scan_interval
        self.scan_duration = scan_duration
        self.advertising_interval = advertising_interval
        self.radio_range = radio_range
        self.route_points = route_points
        self.packets = packets
        # own messages that are not available yet; they do not occupy memory until admitted
        # (see admit_scheduled_messages)
        self.scheduled_packets = []
        self.transfer_speed = transfer_speed
        self.vertex_index = vertex_index
        self.edge_position = edge_position
        self.single_advertising_consumption = single_advertising_consumption
        self.loses_energy = loses_energy
        self.busy_until = -1

        # energy consumed since t=0, in uAh
        self.consumed_power = 0.0

        # bytes sent/received since t=0 (see Simulation.charge_transmission_energy)
        self.bytes_sent = 0
        self.bytes_received = 0

        # time (ms) up to which the baseline energy cost has been charged
        # (see Simulation._accrue_baseline_energy)
        self.last_energy_update_time = 0

        # memory reserved for the ongoing exchange (offers, requests, info packets),
        # which is not stored in self.packets (see consume_memory/free_memory)
        self.reserved_memory = 0

        # packets with tokens_amount below this value may be removed to make room for a new packet
        self.low_priority_tokens_threshold = low_priority_tokens_threshold

        # circular buffers of recently met device/group addresses, used to choose the better
        # carrier of one-token packets (see record_meeting, get_one_token_packets)
        self.last_met_devices_size = last_met_devices_size
        self.last_met_groups_size = last_met_groups_size
        self.last_met_devices = [None] * last_met_devices_size
        self.last_met_groups = [None] * last_met_groups_size
        self.last_met_devices_write_index = 0
        self.last_met_groups_write_index = 0

        # circular buffer of (sender_address, id) of packets already received as the final recipient,
        # so they are not requested again; protects only the last received_register_size packets
        self.received_register_size = received_register_size
        self.received_register = [None] * received_register_size
        self.received_register_write_index = 0

        # id for packets created by this device during the simulation (e.g. acknowledgement carriers);
        # Simulation.add_devices_from_file sets it to the first id not used by messages from the file
        self.next_packet_id = 1

    def has_run_out_of_energy(self):
        """A device with loses_energy=False never runs out. The consequences are decided by
        Simulation.shut_down_devices_without_energy."""
        return self.loses_energy and self.consumed_power >= self.battery_capacity

    def move(self, time):
        """Moves the device along its route by the distance covered in time ms (may pass several waypoints)."""
        reachable_distance = self.speed * time / 1000.0

        while reachable_distance > 0:
            next_vertex_index = (self.vertex_index + 1) % len(self.route_points)
            p1 = self.route_points[self.vertex_index]
            p2 = self.route_points[next_vertex_index]

            edge_length = math.sqrt(pow((p2[0] - p1[0]), 2) + pow((p2[1] - p1[1]), 2))

            distance_left_on_edge = edge_length * (1.0 - self.edge_position)

            if reachable_distance >= distance_left_on_edge:
                reachable_distance -= distance_left_on_edge
                self.vertex_index = next_vertex_index
                self.edge_position = 0.0
            else:
                self.edge_position = self.edge_position + (reachable_distance / edge_length) if edge_length > 0 else 0
                reachable_distance = 0

    def get_coordinates(self):
        next_vertex_index = (self.vertex_index + 1) % len(self.route_points)
        x_vector = self.route_points[next_vertex_index][0] - self.route_points[self.vertex_index][0]
        y_vector = self.route_points[next_vertex_index][1] - self.route_points[self.vertex_index][1]
        return [self.route_points[self.vertex_index][0] + x_vector * self.edge_position,
                self.route_points[self.vertex_index][1] + y_vector * self.edge_position]

    def get_coordinates_after_time(self, elapsed_time):
        """Like move() followed by get_coordinates(), but without changing the device state."""
        reachable_distance = self.speed * elapsed_time / 1000.0
        vertex_index = self.vertex_index
        edge_position = self.edge_position

        while reachable_distance > 0:
            next_vertex_index = (vertex_index + 1) % len(self.route_points)
            p1 = self.route_points[vertex_index]
            p2 = self.route_points[next_vertex_index]

            edge_length = math.sqrt(pow((p2[0] - p1[0]), 2) + pow((p2[1] - p1[1]), 2))

            distance_left_on_edge = edge_length * (1.0 - edge_position)

            if reachable_distance >= distance_left_on_edge:
                reachable_distance -= distance_left_on_edge
                vertex_index = next_vertex_index
                edge_position = 0.0
            else:
                edge_position = edge_position + (reachable_distance / edge_length) if edge_length > 0 else 0
                reachable_distance = 0

        next_vertex_index = (vertex_index + 1) % len(self.route_points)
        x_vector = self.route_points[next_vertex_index][0] - self.route_points[vertex_index][0]
        y_vector = self.route_points[next_vertex_index][1] - self.route_points[vertex_index][1]
        return [self.route_points[vertex_index][0] + x_vector * edge_position,
                self.route_points[vertex_index][1] + y_vector * edge_position]

    def get_first_advertisement_time_after(self, time_start):
        """First advertisement time >= time_start; all devices count advertisements from t=0."""
        return math.ceil(time_start / self.advertising_interval) * self.advertising_interval

    def is_time_in_scanning_window(self, time):
        position_in_cycle = time % self.scan_interval
        return position_in_cycle < self.scan_duration

    def get_packets_addressed_to(self, recipient_address, current_time):
        """Available own individual packets addressed to recipient_address, most tokens first."""
        packets = [packet for packet in self.packets
                   if not packet.is_recipient_group
                   and packet.recipient_address == recipient_address
                   and packet.available_from <= current_time]
        packets.sort(key=lambda packet: packet.tokens_amount, reverse=True)
        return packets

    def get_packets_addressed_to_group(self, group_address, current_time):
        """Available own group packets addressed to group_address, fewest tokens first
        (stage 3b offers them in this order, so they survive truncation to the MTU)."""
        packets = [packet for packet in self.packets
                   if packet.is_recipient_group
                   and packet.recipient_address == group_address
                   and packet.available_from <= current_time]
        packets.sort(key=lambda packet: packet.tokens_amount)
        return packets

    def get_available_memory(self, current_time):
        """Free memory in bytes: capacity minus stored packets and memory reserved for the ongoing exchange."""
        used_by_packets = 0

        # packets that become available only in the future are not counted
        for packet in self.packets:
            if packet.available_from <= current_time:
                used_by_packets += packet.get_transmission_length()
        return self.available_memory - used_by_packets - self.reserved_memory

    def consume_memory(self, amount):
        self.reserved_memory += amount

    def free_memory(self, amount):
        self.reserved_memory -= amount

    def add_packet_if_memory_available(self, packet, current_time, is_removing_allowed, check_feasibility_before_removing=True,
                                       protected_address=None, protected_group_address=None):
        """Stores the packet, available from current_time, if it fits in memory.

        If it does not fit, low priority packets (tokens_amount below low_priority_tokens_threshold) may be
        removed, fewest tokens first. Packets addressed to protected_address or protected_group_address
        (the current communication partner) are never removed. With check_feasibility_before_removing,
        packets are removed only if removing all candidates frees enough space; otherwise they are removed
        one by one until the packet fits or no candidates are left. A packet that still does not fit is lost.

        Returns (was_added, evicted_packets), where evicted_packets is a list of (index, packet) pairs,
        so the caller can undo the call.
        """
        packet_length = packet.get_transmission_length()
        evicted_packets = []

        if packet_length > self.get_available_memory(current_time) and is_removing_allowed:
            removable_packets = sorted(
                (p for p in self.packets
                 if p.tokens_amount < self.low_priority_tokens_threshold
                 and not (p.is_recipient_group and p.recipient_address == protected_group_address)
                 and not (not p.is_recipient_group and p.recipient_address == protected_address)),
                key=lambda p: p.tokens_amount
            )
            if check_feasibility_before_removing:
                freeable_memory = sum(p.get_transmission_length() for p in removable_packets)
                should_attempt_removal = packet_length <= self.get_available_memory(current_time) + freeable_memory
            else:
                should_attempt_removal = True

            if should_attempt_removal:
                for removable_packet in removable_packets:
                    if packet_length <= self.get_available_memory(current_time):
                        break
                    # the index lets an undo restore the original order of self.packets, which matters
                    # because stable sorts by tokens_amount break ties by that order
                    removed_index = self.packets.index(removable_packet)
                    self.remove_packet(removable_packet)
                    evicted_packets.append((removed_index, removable_packet))

        if packet_length > self.get_available_memory(current_time):
            return False, evicted_packets  # the packet is lost

        packet.available_from = current_time
        self.packets.append(packet)
        return True, evicted_packets

    def admit_scheduled_messages(self, current_time, check_feasibility_before_removing,
                                 protected_address=None, protected_group_address=None):
        """Moves own messages that have become available from scheduled_packets to packets, using
        add_packet_if_memory_available (a message that does not fit is lost). During a contact,
        protected_address/protected_group_address protect packets addressed to the partner."""
        due_messages = [packet for packet in self.scheduled_packets if packet.available_from <= current_time]
        self.scheduled_packets = [packet for packet in self.scheduled_packets if packet.available_from > current_time]

        for packet in due_messages:
            self.add_packet_if_memory_available(packet, current_time, True, check_feasibility_before_removing,
                                                protected_address, protected_group_address)

    def remove_packet(self, packet):
        self.packets.remove(packet)

    def allocate_packet_id(self):
        packet_id = self.next_packet_id
        self.next_packet_id += 1
        return packet_id

    def has_packet(self, sender_address, packet_id):
        """(sender_address, packet_id) uniquely identifies a packet."""
        return any(packet.sender_address == sender_address and packet.id == packet_id for packet in self.packets)

    def _count_announceable_packets(self, current_time, other_device, tokens_predicate):
        """Counts available own packets matching tokens_predicate, skipping packets addressed directly
        to self or other_device (those are handled only by stage 3)."""
        count = 0
        for packet in self.packets:
            if packet.available_from > current_time:
                continue
            if is_addressed_directly_to(packet, self) or is_addressed_directly_to(packet, other_device):
                continue
            if not tokens_predicate(packet.tokens_amount):
                continue
            count += 1
        return count

    def get_info_packet_length(self, current_time, other_device):
        """Number of records in the spraying info packet (packets with more than one token)."""
        return self._count_announceable_packets(current_time, other_device, lambda tokens: tokens > 1)

    def get_one_token_info_packet_length(self, current_time, other_device):
        """Number of records in the optimization phase info packet (one-token packets)."""
        return self._count_announceable_packets(current_time, other_device, lambda tokens: tokens == 1)

    def prepare_request_for_another_device(self, available_memory, current_time, other_device):
        """Selects own packets to spray to other_device, most tokens first, while they fit in available_memory.

        Skips one-token packets, packets addressed directly to self or other_device and packets
        other_device already has.
        """
        candidates = [packet for packet in self.packets
                      if packet.available_from <= current_time
                      and packet.tokens_amount > 1
                      and not is_addressed_directly_to(packet, self)
                      and not is_addressed_directly_to(packet, other_device)
                      and not other_device.has_packet(packet.sender_address, packet.id)]
        candidates.sort(key=lambda packet: packet.tokens_amount, reverse=True)

        selected_packets = []
        used_memory = 0
        for packet in candidates:
            packet_length = packet.get_transmission_length()
            if used_memory + packet_length <= available_memory:
                selected_packets.append(packet)
                used_memory += packet_length

        return selected_packets

    def select_packets_to_request(self, offered_packets, available_memory, prioritize_fewest_tokens=False):
        """Stage 3: selects offered packets to request, while they fit in available_memory.

        Skips packets this device already has or has already received (see has_received). Most tokens
        first, or fewest first with prioritize_fewest_tokens.
        """
        candidates = [packet for packet in offered_packets
                      if not self.has_packet(packet.sender_address, packet.id)
                      and not self.has_received(packet.sender_address, packet.id)]
        candidates.sort(key=lambda packet: packet.tokens_amount, reverse=not prioritize_fewest_tokens)

        selected_packets = []
        used_memory = 0
        for packet in candidates:
            packet_length = packet.get_transmission_length()
            if used_memory + packet_length <= available_memory:
                selected_packets.append(packet)
                used_memory += packet_length

        return selected_packets

    def record_meeting(self, other_device):
        self.last_met_devices[self.last_met_devices_write_index] = other_device.address
        self.last_met_devices_write_index = (self.last_met_devices_write_index + 1) % self.last_met_devices_size

        self.last_met_groups[self.last_met_groups_write_index] = other_device.group_address
        self.last_met_groups_write_index = (self.last_met_groups_write_index + 1) % self.last_met_groups_size

    def record_received(self, sender_address, packet_id):
        self.received_register[self.received_register_write_index] = (sender_address, packet_id)
        self.received_register_write_index = (self.received_register_write_index + 1) % self.received_register_size

    def has_received(self, sender_address, packet_id):
        """True if this device has received the packet as its final recipient (even if no longer stored)."""
        return (sender_address, packet_id) in self.received_register

    def get_one_token_packets(self, current_time, other_device, use_buffer_occupancy=False):
        """Selects one-token packets to hand over to other_device, because it has met their recipient
        (device or group) more often than this device.

        Packets chosen by last_met_devices come first, then those chosen by last_met_groups. Skips packets
        other_device already has and packets addressed directly to self or other_device.
        """
        device_based_packets = []
        group_based_packets = []

        for packet in self.packets:
            if packet.tokens_amount != 1 or packet.available_from > current_time:
                continue

            if other_device.has_packet(packet.sender_address, packet.id):
                continue

            if is_addressed_directly_to(packet, self) or is_addressed_directly_to(packet, other_device):
                continue

            if packet.is_recipient_group:
                own_ratio = last_met_ratio(self.last_met_groups, self.last_met_groups_size,
                                           packet.recipient_address, use_buffer_occupancy)
                other_ratio = last_met_ratio(other_device.last_met_groups, other_device.last_met_groups_size,
                                             packet.recipient_address, use_buffer_occupancy)
                if other_ratio > own_ratio:
                    group_based_packets.append(packet)
            else:
                own_ratio = last_met_ratio(self.last_met_devices, self.last_met_devices_size,
                                           packet.recipient_address, use_buffer_occupancy)
                other_ratio = last_met_ratio(other_device.last_met_devices, other_device.last_met_devices_size,
                                             packet.recipient_address, use_buffer_occupancy)
                if other_ratio > own_ratio:
                    device_based_packets.append(packet)

        return device_based_packets + group_based_packets
