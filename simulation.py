"""Simulation of the whole network: device discovery, message exchange and metrics."""
import copy
import math
from itertools import chain

from device import Device
from json_utils import read_json_from_file
from packet import Packet


class Simulation:

    def __init__(self,
                 check_eviction_feasibility_before_removing=True,
                 low_priority_tokens_threshold=2,
                 initial_message_tokens=16,
                 packet_length_limit=4096,
                 last_met_devices_size=250,
                 last_met_groups_size=500,
                 received_register_size=250,
                 shut_down_devices_without_energy=False,
                 enable_optimization_phase=True,
                 use_buffer_occupancy_in_one_token_ratio=False):
        # devices stored under their addresses
        self.devices = {}
        self.initial_message_tokens = initial_message_tokens

        # strategy of removing low priority packets when a new packet does not fit
        # (see Device.add_packet_if_memory_available): True - remove only if removing all candidates
        # frees enough space, False - remove one by one regardless
        self.check_eviction_feasibility_before_removing = check_eviction_feasibility_before_removing

        # whether a device that has run out of energy (Device.has_run_out_of_energy) stops communicating;
        # it keeps moving either way
        self.shut_down_devices_without_energy = shut_down_devices_without_energy

        # whether exchange_messages runs the optimization phase (exchange of last-met buffers
        # and one-token packets)
        self.enable_optimization_phase = enable_optimization_phase

        # denominator of last_met_ratio in Device.get_one_token_packets: False - full buffer size,
        # True - number of filled buffer entries
        self.use_buffer_occupancy_in_one_token_ratio = use_buffer_occupancy_in_one_token_ratio

        # MTU - maximum size of every packet sent, including offers, requests and info packets
        # (see cap_records_to_mtu); also limits how many acknowledgements a message packet can carry
        self.packet_length_limit = packet_length_limit

        # passed to every device created in add_devices_from_file
        self.low_priority_tokens_threshold = low_priority_tokens_threshold
        self.last_met_devices_size = last_met_devices_size
        self.last_met_groups_size = last_met_groups_size
        self.received_register_size = received_register_size

        # individual message delivery metrics, keyed by (sender_address, id)
        self._message_available_from = {}  # availableFrom of every message from the input file
        self._delivered_at = {}  # time of the first delivery to the recipient
        self._acknowledged_at = {}  # time the acknowledgement first reached the sender

        # group message delivery metrics, keyed by (sender_address, id)
        self._group_message_available_from = {}
        self._group_message_target_group = {}  # recipient group address
        self._group_message_received_by = {}  # addresses of group members that have received the message
        self._group_message_delivered_to_all_at = {}  # time the message reached the whole group
        self._group_member_count_cache = {}  # {group_address: number of members}

    def add_devices_from_file(self, devices_file_path, messages_file_path):
        devices_json = read_json_from_file(devices_file_path)
        messages = read_json_from_file(messages_file_path)

        grouped_messages = {}

        for message in messages:
            sender = message["senderAddress"]

            if sender not in grouped_messages:
                grouped_messages[sender] = []

            packet = Packet(
                sender_address=message['senderAddress'],
                recipient_address=message['recipientAddress'],
                is_recipient_group=message['isRecipientGroup'],
                available_from=message['availableFrom'],
                tokens_amount=self.initial_message_tokens,
                packet_id=None,  # assigned below, after sorting by available_from
                acknowledgements=message.get('acknowledgements', []),
                length=message['length']
            )

            grouped_messages[sender].append(packet)

        for device_data in devices_json:
            route_file_path = device_data['routeFilePath']
            route_json = read_json_from_file(route_file_path)

            if device_data['address'] not in grouped_messages:
                grouped_messages[device_data['address']] = []

            own_messages = grouped_messages[device_data['address']]
            own_messages.sort(key=lambda packet: packet.available_from)

            device = Device(
                address=device_data['address'],
                group_address=device_data['groupAddress'],
                speed=device_data['speed'],
                available_memory=device_data['availableMemory'] * 1000,  # kilobytes -> bytes
                battery_capacity=device_data['batteryCapacity'],
                radio_off_power_consumption=device_data['radioOffPowerConsumption'],
                sending_power_consumption=device_data['sendingPowerConsumption'],
                receiving_power_consumption=device_data['receivingPowerConsumption'],
                radio_range=device_data['radioRange'],
                scan_interval=device_data['scanInterval'],
                scan_duration=device_data['scanDuration'],
                advertising_interval=device_data['advertisingInterval'],
                transfer_speed=device_data['transferSpeed'],
                route_points=route_json['route'],
                packets=[],
                vertex_index=0,
                edge_position=0,
                low_priority_tokens_threshold=self.low_priority_tokens_threshold,
                last_met_devices_size=self.last_met_devices_size,
                last_met_groups_size=self.last_met_groups_size,
                received_register_size=self.received_register_size,
                loses_energy=device_data.get('losesEnergy', True),
            )

            packet_id = 1
            for packet in own_messages:
                packet.id = packet_id
                packet_id += 1
            device.next_packet_id = packet_id

            # register messages for the delivery metrics; group sizes are counted lazily
            # (see _count_group_members), because not all devices are loaded yet
            for packet in own_messages:
                if not packet.is_recipient_group:
                    self._message_available_from[(packet.sender_address, packet.id)] = packet.available_from
                else:
                    self._group_message_available_from[(packet.sender_address, packet.id)] = packet.available_from
                    self._group_message_target_group[(packet.sender_address, packet.id)] = packet.recipient_address

            # own messages wait in scheduled_packets until available_from (see admit_scheduled_messages)
            device.scheduled_packets = own_messages

            self.devices[device.address] = device

    def move_all(self, time_step):
        for device in self.devices.values():
            device.move(time_step)

    def admit_scheduled_messages(self, current_time):
        """Admits own messages that have become available on every device (see Device.admit_scheduled_messages).

        Called once per step, before exchange_messages. Devices that have a contact in the step are also
        admitted at the exact contact time in exchange_messages.
        """
        for device in self.devices.values():
            device.admit_scheduled_messages(current_time, self.check_eviction_feasibility_before_removing)

    def cleanup_after_communication(self, current_time, devices):
        """Cleans up the given devices after a contact (packets not yet available are ignored).

        Removes:
        1. duplicates (same sender_address and id), keeping the one with the most tokens; the optimization
           phase decides unilaterally, so it can occasionally deliver a duplicate one-token packet,
        2. individual packets acknowledged by any packet stored on the device (an acknowledgement carrier's
           recipient_address is the sender of the acknowledged message).

        Also records the first delivery of each message and the first arrival of its acknowledgement
        at the original sender, for the metrics.
        """
        for device in devices:
            available_packets = [packet for packet in device.packets if packet.available_from <= current_time]

            acknowledged_sender_and_id = set()
            for packet in available_packets:
                if not packet.is_recipient_group:
                    for acknowledged_id in packet.acknowledgements:
                        acknowledged_sender_and_id.add((packet.recipient_address, acknowledged_id))

                        # the acknowledgement has arrived once its carrier is at the original sender
                        if packet.recipient_address == device.address:
                            self._acknowledged_at.setdefault((device.address, acknowledged_id), current_time)

                # delivery of a message (not a bare acknowledgement carrier) to its recipient
                if (not packet.is_recipient_group and packet.recipient_address == device.address
                        and packet.sender_address != device.address and not packet.is_acknowledgement_carrier()):
                    self._delivered_at.setdefault((packet.sender_address, packet.id), current_time)

                # delivery of a group packet to one member (other than the sender); once the last
                # missing member has it, the packet counts as delivered to the whole group
                if (packet.is_recipient_group and packet.recipient_address == device.group_address
                        and packet.sender_address != device.address):
                    key = (packet.sender_address, packet.id)
                    received_by = self._group_message_received_by.setdefault(key, set())
                    if device.address not in received_by:
                        received_by.add(device.address)
                        if len(received_by) >= self._count_group_message_targets(packet.sender_address, packet.recipient_address):
                            self._group_message_delivered_to_all_at.setdefault(key, current_time)

            packet_to_keep = {}
            for packet in available_packets:
                key = (packet.sender_address, packet.id)
                if key not in packet_to_keep or packet.tokens_amount > packet_to_keep[key].tokens_amount:
                    packet_to_keep[key] = packet

            for packet in available_packets:
                key = (packet.sender_address, packet.id)
                is_duplicate = packet_to_keep[key] is not packet
                is_acknowledged = not packet.is_recipient_group and key in acknowledged_sender_and_id
                if is_duplicate or is_acknowledged:
                    device.remove_packet(packet)

    def receive_and_acknowledge(self, current_time, packets_per_device):
        """Every device receives up to packets_per_device packets delivered to it or its group, fewest tokens first.

        Received individual packets are acknowledged; every received packet is removed and recorded in the
        received register. Bare acknowledgement carriers count towards the limit but are not acknowledged.
        Packets sent by the device itself are not received. packets_per_device=None means no limit.
        """
        for device in self.devices.values():
            delivered_packets = [packet for packet in device.packets
                                 if packet.available_from <= current_time
                                 and packet.sender_address != device.address
                                 and ((not packet.is_recipient_group and packet.recipient_address == device.address)
                                      or (packet.is_recipient_group and packet.recipient_address == device.group_address))]
            delivered_packets.sort(key=lambda packet: packet.tokens_amount)

            for packet in delivered_packets[:packets_per_device]:
                if not packet.is_recipient_group and not packet.is_acknowledgement_carrier():
                    self.acknowledge_packet(device, packet.sender_address, packet.id, current_time)

                # acknowledge_packet may have already evicted this packet to make room for a carrier
                if packet in device.packets:
                    device.remove_packet(packet)
                device.record_received(packet.sender_address, packet.id)

    def acknowledge_packet(self, device, sender_address, delivered_packet_id, current_time):
        """Appends the acknowledgement (3 bytes) to the first packet from device to sender_address that has
        not been sprayed yet (full token count) and still fits in the MTU.

        Otherwise creates a new carrier without payload, added through add_packet_if_memory_available;
        if it does not fit, the acknowledgement is lost.
        """
        for packet in device.packets:
            if (not packet.is_recipient_group
                    and packet.recipient_address == sender_address
                    and packet.sender_address == device.address
                    and packet.available_from <= current_time
                    and packet.tokens_amount == self.initial_message_tokens
                    and packet.get_transmission_length() + 3 <= self.packet_length_limit):
                packet.acknowledgements.append(delivered_packet_id)
                return

        device.add_packet_if_memory_available(Packet(
            sender_address=device.address,
            recipient_address=sender_address,
            is_recipient_group=False,
            available_from=current_time,
            tokens_amount=self.initial_message_tokens,
            packet_id=device.allocate_packet_id(),
            acknowledgements=[delivered_packet_id],
            length=0,
        ), current_time, True, self.check_eviction_feasibility_before_removing)

    def calculate_distance_between_devices(self, device1, device2):
        device1_coordinates = device1.get_coordinates()
        device2_coordinates = device2.get_coordinates()
        distance = math.hypot(device2_coordinates[0] - device1_coordinates[0], device2_coordinates[1] - device1_coordinates[1])
        return distance

    def calculate_distance_between_devices_after_time(self, device1, device2, time_for_moving):
        """Distance between the devices after time_for_moving ms; their positions are restored afterwards."""
        advertiser_vertex_index = device1.vertex_index
        advertiser_edge_position = device1.edge_position

        scanner_vertex_index = device2.vertex_index
        scanner_edge_position = device2.edge_position

        device1.move(time_for_moving)
        device2.move(time_for_moving)

        distance = self.calculate_distance_between_devices(device1, device2)

        device1.vertex_index = advertiser_vertex_index
        device1.edge_position = advertiser_edge_position

        device2.vertex_index = scanner_vertex_index
        device2.edge_position = scanner_edge_position

        return distance

    def are_devices_in_range_after_time(self, device1, device2, time_for_moving):
        radio_range = min(device1.radio_range, device2.radio_range)
        if self.calculate_distance_between_devices_after_time(device1, device2, time_for_moving) > radio_range:
            return False
        return True

    def _cached_coordinates_after_time(self, device, elapsed_time, cache):
        """device.get_coordinates_after_time with results cached under (address, elapsed_time)."""
        key = (device.address, elapsed_time)
        coordinates = cache.get(key)
        if coordinates is None:
            coordinates = device.get_coordinates_after_time(elapsed_time)
            cache[key] = coordinates
        return coordinates

    def get_sorted_contact_moments(self, time_start, time_end):
        """All (advertisement_time, distance, advertiser, scanner) contacts in [time_start, time_end),
        sorted by time and then by distance (on a tie, the closer device wins)."""
        contact_moments = []
        step_seconds = (time_end - time_start) / 1000.0
        # positions within this step, shared by all advertiser-scanner pairs
        position_cache = {}
        for advertiser in self.devices.values():
            for scanner in self.devices.values():
                if advertiser is scanner:
                    continue

                # the devices cannot approach each other faster than the sum of their speeds, so a pair
                # that cannot get within range during the whole step is skipped (the result is unchanged)
                current_distance = self.calculate_distance_between_devices(advertiser, scanner)
                max_possible_closing_distance = (advertiser.speed + scanner.speed) * step_seconds
                radio_range = min(advertiser.radio_range, scanner.radio_range)
                if current_distance - max_possible_closing_distance > radio_range:
                    continue

                advertisement_time = advertiser.get_first_advertisement_time_after(time_start)

                while advertisement_time < time_end:

                    if scanner.is_time_in_scanning_window(advertisement_time):

                        elapsed_time = advertisement_time - time_start
                        advertiser_coordinates = self._cached_coordinates_after_time(advertiser, elapsed_time, position_cache)
                        scanner_coordinates = self._cached_coordinates_after_time(scanner, elapsed_time, position_cache)
                        distance_when_advertisement = math.hypot(scanner_coordinates[0] - advertiser_coordinates[0],
                                                                 scanner_coordinates[1] - advertiser_coordinates[1])

                        if distance_when_advertisement <= radio_range:
                            contact_moments.append((advertisement_time, distance_when_advertisement, advertiser, scanner))

                    advertisement_time += advertiser.advertising_interval

        contact_moments.sort(key=lambda contact_moment: (contact_moment[0], contact_moment[1]))
        return contact_moments

    def calculate_transmission_time(self, device1, device2, length):
        transmission_speed = min(device1.transfer_speed, device2.transfer_speed)
        return length / transmission_speed

    def charge_transmission_energy(self, sender, receiver, duration_ms):
        """Charges the energy of a one-way transmission lasting duration_ms and adds the transmitted bytes
        to bytes_sent/bytes_received (round() removes floating point noise)."""
        duration_seconds = duration_ms / 1000.0
        sender.consumed_power += duration_seconds * sender.sending_power_consumption
        receiver.consumed_power += duration_seconds * receiver.receiving_power_consumption

        transmission_speed = min(sender.transfer_speed, receiver.transfer_speed)
        length = round(duration_ms * transmission_speed)
        sender.bytes_sent += length
        receiver.bytes_received += length

    def _accrue_baseline_energy(self, device, current_time):
        """Charges the cost of scanning, advertising and the idle radio from last_energy_update_time to
        current_time. Safe to call many times per step; a device that has been shut down is not charged."""
        elapsed_seconds = (current_time - device.last_energy_update_time) / 1000.0
        device.last_energy_update_time = current_time
        if elapsed_seconds <= 0:
            return
        if self.shut_down_devices_without_energy and device.has_run_out_of_energy():
            return

        scan_fraction = device.scan_duration / device.scan_interval

        scan_cost = scan_fraction * elapsed_seconds * device.receiving_power_consumption
        advertisement_count = elapsed_seconds / (device.advertising_interval / 1000.0)
        advertising_cost = advertisement_count * device.single_advertising_consumption
        radio_off_cost = (1.0 - scan_fraction) * elapsed_seconds * device.radio_off_power_consumption

        device.consumed_power += scan_cost + advertising_cost + radio_off_cost

    def update_energy_metrics(self, current_time):
        """Charges the baseline energy cost of every device up to current_time; called once per step."""
        for device in self.devices.values():
            self._accrue_baseline_energy(device, current_time)

    def get_power_consumption(self):
        """{address: energy consumed since t=0 in uAh}"""
        return {address: device.consumed_power for address, device in self.devices.items()}

    def _communication_energy_costs(self, current_time):
        """Energy consumed by every device minus what it would have consumed with the radio off all the time."""
        elapsed_seconds = current_time / 1000.0
        return [
            device.consumed_power - device.radio_off_power_consumption * elapsed_seconds
            for device in self.devices.values()
        ]

    def get_average_communication_energy_cost(self, current_time):
        costs = self._communication_energy_costs(current_time)
        if not costs:
            return 0.0
        return sum(costs) / len(costs)

    # all variances below are population variances
    def get_communication_energy_cost_variance(self, current_time):
        costs = self._communication_energy_costs(current_time)
        if not costs:
            return 0.0
        average = sum(costs) / len(costs)
        return sum((cost - average) ** 2 for cost in costs) / len(costs)

    def get_average_bytes_sent(self):
        if not self.devices:
            return 0.0
        return sum(device.bytes_sent for device in self.devices.values()) / len(self.devices)

    def get_bytes_sent_variance(self):
        if not self.devices:
            return 0.0
        values = [device.bytes_sent for device in self.devices.values()]
        average = sum(values) / len(values)
        return sum((value - average) ** 2 for value in values) / len(values)

    def get_average_bytes_received(self):
        if not self.devices:
            return 0.0
        return sum(device.bytes_received for device in self.devices.values()) / len(self.devices)

    def get_bytes_received_variance(self):
        if not self.devices:
            return 0.0
        values = [device.bytes_received for device in self.devices.values()]
        average = sum(values) / len(values)
        return sum((value - average) ** 2 for value in values) / len(values)

    def get_dead_device_ratio(self):
        """Share of devices that have run out of energy (meaningful only with shut_down_devices_without_energy)."""
        if not self.devices:
            return 0.0
        dead_count = sum(1 for device in self.devices.values() if device.has_run_out_of_energy())
        return dead_count / len(self.devices)

    def _count_available_individual_messages(self, current_time):
        return sum(1 for available_from in self._message_available_from.values() if available_from <= current_time)

    def get_individual_delivery_ratio(self, current_time):
        """Delivered / available individual messages; each message counts at most once."""
        available_count = self._count_available_individual_messages(current_time)
        if available_count == 0:
            return 0.0
        return len(self._delivered_at) / available_count

    def get_individual_confirmed_delivery_ratio(self, current_time):
        """Like get_individual_delivery_ratio, but counts only messages whose acknowledgement reached the sender."""
        available_count = self._count_available_individual_messages(current_time)
        if available_count == 0:
            return 0.0
        return len(self._acknowledged_at) / available_count

    def _individual_time_in_network_durations(self, current_time):
        """Time (ms) each available individual message has spent in the network: until its first
        delivery or, if not delivered yet, until current_time."""
        return [
            self._delivered_at.get(key, current_time) - available_from
            for key, available_from in self._message_available_from.items()
            if available_from <= current_time
        ]

    def get_average_individual_time_in_network(self, current_time):
        durations = self._individual_time_in_network_durations(current_time)
        if not durations:
            return 0.0
        return sum(durations) / len(durations)

    def get_individual_time_in_network_variance(self, current_time):
        durations = self._individual_time_in_network_durations(current_time)
        if not durations:
            return 0.0
        average = sum(durations) / len(durations)
        return sum((duration - average) ** 2 for duration in durations) / len(durations)

    def get_average_individual_delivery_time(self):
        """Average delivery time (ms) of the delivered individual messages. Messages still in transit
        are ignored, so the value is meaningful only at the end of the simulation."""
        if not self._delivered_at:
            return 0.0
        total_time = sum(delivered_time - self._message_available_from[key] for key, delivered_time in self._delivered_at.items())
        return total_time / len(self._delivered_at)

    def _count_group_members(self, group_address):
        if group_address not in self._group_member_count_cache:
            self._group_member_count_cache[group_address] = sum(
                1 for device in self.devices.values() if device.group_address == group_address)
        return self._group_member_count_cache[group_address]

    def _count_group_message_targets(self, sender_address, group_address):
        """Group members the message must reach, excluding the sender if it is a member."""
        total = self._count_group_members(group_address)
        sender_device = self.devices.get(sender_address)
        if sender_device is not None and sender_device.group_address == group_address:
            total -= 1
        return total

    def _count_available_group_messages(self, current_time):
        return sum(1 for available_from in self._group_message_available_from.values() if available_from <= current_time)

    def get_group_delivery_ratio(self, current_time):
        """Group messages that reached all members of their group / available group messages."""
        available_count = self._count_available_group_messages(current_time)
        if available_count == 0:
            return 0.0
        return len(self._group_message_delivered_to_all_at) / available_count

    def _group_reach_ratios(self, current_time):
        """For every available group message, the fraction of its target members reached so far."""
        reach_ratios = []
        for key, available_from in self._group_message_available_from.items():
            if available_from > current_time:
                continue

            sender_address, _ = key
            target_count = self._count_group_message_targets(sender_address, self._group_message_target_group[key])
            if target_count == 0:
                reach_ratios.append(1.0)  # no members other than the sender
                continue

            reached_count = len(self._group_message_received_by.get(key, ()))
            reach_ratios.append(reached_count / target_count)
        return reach_ratios

    def get_average_group_reach_ratio(self, current_time):
        reach_ratios = self._group_reach_ratios(current_time)
        if not reach_ratios:
            return 0.0
        return sum(reach_ratios) / len(reach_ratios)

    def get_group_reach_ratio_variance(self, current_time):
        reach_ratios = self._group_reach_ratios(current_time)
        if not reach_ratios:
            return 0.0
        average = sum(reach_ratios) / len(reach_ratios)
        return sum((ratio - average) ** 2 for ratio in reach_ratios) / len(reach_ratios)

    def _get_memory_usage_ratios(self, current_time):
        """Memory usage (0-1) of every device, including memory reserved for the ongoing exchange."""
        return [
            (device.available_memory - device.get_available_memory(current_time)) / device.available_memory
            for device in self.devices.values()
        ]

    def get_average_memory_usage(self, current_time):
        usage_ratios = self._get_memory_usage_ratios(current_time)
        if not usage_ratios:
            return 0.0
        return sum(usage_ratios) / len(usage_ratios)

    def get_memory_usage_variance(self, current_time):
        usage_ratios = self._get_memory_usage_ratios(current_time)
        if not usage_ratios:
            return 0.0
        average = sum(usage_ratios) / len(usage_ratios)
        return sum((usage - average) ** 2 for usage in usage_ratios) / len(usage_ratios)

    def get_high_memory_usage_device_ratio(self, current_time, high_usage_threshold=0.9):
        """Share of devices whose memory usage exceeds high_usage_threshold."""
        usage_ratios = self._get_memory_usage_ratios(current_time)
        if not usage_ratios:
            return 0.0
        high_usage_count = sum(1 for usage in usage_ratios if usage > high_usage_threshold)
        return high_usage_count / len(usage_ratios)

    def max_records_under_mtu(self, header_size, record_size):
        """Number of whole fixed-size records that fit in one packet; the rest waits for the next contact."""
        return max(0, (self.packet_length_limit - header_size) // record_size)

    def cap_records_to_mtu(self, records, header_size, record_size):
        """Truncates the list to max_records_under_mtu, keeping its order."""
        return records[:self.max_records_under_mtu(header_size, record_size)]

    def cap_record_count_to_mtu(self, count, header_size, record_size):
        """Like cap_records_to_mtu, for a record count (info packets)."""
        return min(count, self.max_records_under_mtu(header_size, record_size))

    def announce_transfer_count(self, advertiser, scanner, current_time):
        """Both devices announce a 2-byte count of the packets they are going to send (advertiser first).
        Used where no offer or info packet precedes the transfer."""
        advertiser_count_time = self.calculate_transmission_time(advertiser, scanner, 2)
        self.charge_transmission_energy(advertiser, scanner, advertiser_count_time)
        current_time += advertiser_count_time

        scanner_count_time = self.calculate_transmission_time(advertiser, scanner, 2)
        self.charge_transmission_energy(scanner, advertiser, scanner_count_time)
        current_time += scanner_count_time

        return current_time

    def transmit_direct_packets(self, sender, receiver, packets_addressed_to_scanner, packets_addressed_to_advertiser,
                                current_time, time_start, is_removing_allowed, remove_from_sender=True):
        """Sends the packets alternately, sender (advertiser) first; when one side has nothing left, the other continues.

        With remove_from_sender the packet is moved, otherwise only a copy is sent. If the devices go out of
        range, the last transfer is undone and the transmission stops. Returns the time after the transmission.
        """
        addressed_to_scanner_packets_counter = 0
        addressed_to_advertiser_packets_counter = 0
        i = 0
        while (addressed_to_scanner_packets_counter < len(packets_addressed_to_scanner)
               or addressed_to_advertiser_packets_counter < len(packets_addressed_to_advertiser)):

            # state needed to undo this transfer
            sender_consumed_power_snapshot = sender.consumed_power
            receiver_consumed_power_snapshot = receiver.consumed_power
            sender_bytes_sent_snapshot = sender.bytes_sent
            sender_bytes_received_snapshot = sender.bytes_received
            receiver_bytes_sent_snapshot = receiver.bytes_sent
            receiver_bytes_received_snapshot = receiver.bytes_received

            advertiser_has_packet_left = addressed_to_scanner_packets_counter < len(packets_addressed_to_scanner)
            scanner_has_packet_left = addressed_to_advertiser_packets_counter < len(packets_addressed_to_advertiser)

            # advertiser's turn
            if (i % 2 == 0 and advertiser_has_packet_left) or not scanner_has_packet_left:
                packet = packets_addressed_to_scanner[addressed_to_scanner_packets_counter]
                transmission_time = self.calculate_transmission_time(sender, receiver, packet.get_transmission_length())
                self.charge_transmission_energy(sender, receiver, transmission_time)
                current_time += transmission_time

                old_available_from = packet.available_from
                was_added, evicted = receiver.add_packet_if_memory_available(packet, current_time, is_removing_allowed,
                                                                             self.check_eviction_feasibility_before_removing,
                                                                             protected_address=sender.address,
                                                                             protected_group_address=sender.group_address)
                added_to_device, removed_from_device, removed_from_index = receiver, None, None

                if remove_from_sender:
                    removed_from_index = sender.packets.index(packet)
                    sender.remove_packet(packet)
                    removed_from_device = sender

                addressed_to_scanner_packets_counter += 1

            # scanner's turn
            else:
                packet = packets_addressed_to_advertiser[addressed_to_advertiser_packets_counter]
                transmission_time = self.calculate_transmission_time(sender, receiver, packet.get_transmission_length())
                self.charge_transmission_energy(receiver, sender, transmission_time)
                current_time += transmission_time

                old_available_from = packet.available_from
                was_added, evicted = sender.add_packet_if_memory_available(packet, current_time, is_removing_allowed,
                                                                           self.check_eviction_feasibility_before_removing,
                                                                           protected_address=receiver.address,
                                                                           protected_group_address=receiver.group_address)
                added_to_device, removed_from_device, removed_from_index = sender, None, None
                if remove_from_sender:
                    removed_from_index = receiver.packets.index(packet)
                    receiver.remove_packet(packet)
                    removed_from_device = receiver

                addressed_to_advertiser_packets_counter += 1

            # out of range: undo exactly what this transfer changed and stop. Packets go back to their
            # original positions, because stable sorts by tokens_amount break ties by list order
            if not self.are_devices_in_range_after_time(sender, receiver, current_time - time_start):
                if was_added:
                    added_to_device.packets.remove(packet)
                    packet.available_from = old_available_from
                for index, evicted_packet in reversed(evicted):
                    added_to_device.packets.insert(index, evicted_packet)
                if removed_from_device is not None:
                    removed_from_device.packets.insert(removed_from_index, packet)
                sender.consumed_power = sender_consumed_power_snapshot
                receiver.consumed_power = receiver_consumed_power_snapshot
                sender.bytes_sent = sender_bytes_sent_snapshot
                sender.bytes_received = sender_bytes_received_snapshot
                receiver.bytes_sent = receiver_bytes_sent_snapshot
                receiver.bytes_received = receiver_bytes_received_snapshot
                break

            i += 1
        return current_time

    def transmit_direct_group_packets(self, sender, receiver, packets_addressed_to_scanner, packets_addressed_to_advertiser,
                                      current_time, time_start):
        """Like transmit_direct_packets, for group packets in stage 3b. Group packets are always sprayed,
        even to the final recipient: the sender keeps ceil(tokens_amount/2) and the receiver gets a copy with
        floor(tokens_amount/2). A one-token packet is moved as a whole."""
        addressed_to_scanner_packets_counter = 0
        addressed_to_advertiser_packets_counter = 0
        i = 0
        while (addressed_to_scanner_packets_counter < len(packets_addressed_to_scanner)
               or addressed_to_advertiser_packets_counter < len(packets_addressed_to_advertiser)):

            # state needed to undo this transfer
            sender_consumed_power_snapshot = sender.consumed_power
            receiver_consumed_power_snapshot = receiver.consumed_power
            sender_bytes_sent_snapshot = sender.bytes_sent
            sender_bytes_received_snapshot = sender.bytes_received
            receiver_bytes_sent_snapshot = receiver.bytes_sent
            receiver_bytes_received_snapshot = receiver.bytes_received

            # set below depending on whether the packet was moved or split
            old_available_from = None
            old_tokens_amount = None
            removed_from_device = None
            removed_from_index = None

            advertiser_has_packet_left = addressed_to_scanner_packets_counter < len(packets_addressed_to_scanner)
            scanner_has_packet_left = addressed_to_advertiser_packets_counter < len(packets_addressed_to_advertiser)

            # advertiser's turn
            if (i % 2 == 0 and advertiser_has_packet_left) or not scanner_has_packet_left:
                packet = packets_addressed_to_scanner[addressed_to_scanner_packets_counter]
                transmission_time = self.calculate_transmission_time(sender, receiver, packet.get_transmission_length())
                self.charge_transmission_energy(sender, receiver, transmission_time)
                current_time += transmission_time

                if packet.tokens_amount > 1:
                    packet_copy = copy.deepcopy(packet)
                    packet_copy.tokens_amount = math.floor(packet.tokens_amount / 2)
                    old_tokens_amount = packet.tokens_amount
                    packet.tokens_amount = math.ceil(packet.tokens_amount / 2)
                    was_added, evicted = receiver.add_packet_if_memory_available(packet_copy, current_time, True,
                                                                                 self.check_eviction_feasibility_before_removing,
                                                                                 protected_address=sender.address,
                                                                                 protected_group_address=sender.group_address)
                    added_packet, added_to_device = packet_copy, receiver
                else:
                    old_available_from = packet.available_from
                    was_added, evicted = receiver.add_packet_if_memory_available(packet, current_time, True,
                                                                                 self.check_eviction_feasibility_before_removing,
                                                                                 protected_address=sender.address,
                                                                                 protected_group_address=sender.group_address)
                    added_packet, added_to_device = packet, receiver
                    removed_from_index = sender.packets.index(packet)
                    sender.remove_packet(packet)
                    removed_from_device = sender

                addressed_to_scanner_packets_counter += 1

            # scanner's turn
            else:
                packet = packets_addressed_to_advertiser[addressed_to_advertiser_packets_counter]
                transmission_time = self.calculate_transmission_time(sender, receiver, packet.get_transmission_length())
                self.charge_transmission_energy(receiver, sender, transmission_time)
                current_time += transmission_time

                if packet.tokens_amount > 1:
                    packet_copy = copy.deepcopy(packet)
                    packet_copy.tokens_amount = math.floor(packet.tokens_amount / 2)
                    old_tokens_amount = packet.tokens_amount
                    packet.tokens_amount = math.ceil(packet.tokens_amount / 2)
                    was_added, evicted = sender.add_packet_if_memory_available(packet_copy, current_time, True,
                                                                               self.check_eviction_feasibility_before_removing,
                                                                               protected_address=receiver.address,
                                                                               protected_group_address=receiver.group_address)
                    added_packet, added_to_device = packet_copy, sender
                else:
                    old_available_from = packet.available_from
                    was_added, evicted = sender.add_packet_if_memory_available(packet, current_time, True,
                                                                               self.check_eviction_feasibility_before_removing,
                                                                               protected_address=receiver.address,
                                                                               protected_group_address=receiver.group_address)
                    added_packet, added_to_device = packet, sender
                    removed_from_index = receiver.packets.index(packet)
                    receiver.remove_packet(packet)
                    removed_from_device = receiver

                addressed_to_advertiser_packets_counter += 1

            # out of range: undo exactly what this transfer changed and stop (see transmit_direct_packets)
            if not self.are_devices_in_range_after_time(sender, receiver, current_time - time_start):
                if was_added:
                    added_to_device.packets.remove(added_packet)
                    if old_available_from is not None:
                        added_packet.available_from = old_available_from
                for index, evicted_packet in reversed(evicted):
                    added_to_device.packets.insert(index, evicted_packet)
                if old_tokens_amount is not None:
                    packet.tokens_amount = old_tokens_amount
                if removed_from_device is not None:
                    removed_from_device.packets.insert(removed_from_index, packet)
                sender.consumed_power = sender_consumed_power_snapshot
                receiver.consumed_power = receiver_consumed_power_snapshot
                sender.bytes_sent = sender_bytes_sent_snapshot
                sender.bytes_received = sender_bytes_received_snapshot
                receiver.bytes_sent = receiver_bytes_sent_snapshot
                receiver.bytes_received = receiver_bytes_received_snapshot
                break

            i += 1
        return current_time

    def exchange_direct_offers(self, advertiser, scanner, current_time, get_offered_packets):
        """Stage 3 offers: each device lists its packets addressed to the other one (advertiser first).

        A received offer reserves memory on the receiver until build_direct_requests. The transmission
        is always charged, but an offer that does not fit in the receiver's memory is treated as empty.
        Returns the time and both accepted offers with their sizes in bytes.
        """
        offer_from_advertiser = self.cap_records_to_mtu(get_offered_packets(advertiser, scanner, current_time), 2, 9)
        offer_from_advertiser_size = len(offer_from_advertiser) * 9 + 2  # 2-byte header + 9 bytes per packet (sender, size, id)
        advertiser_offer_time = self.calculate_transmission_time(advertiser, scanner, offer_from_advertiser_size)
        self.charge_transmission_energy(advertiser, scanner, advertiser_offer_time)
        current_time += advertiser_offer_time
        if scanner.get_available_memory(current_time) >= offer_from_advertiser_size:
            scanner.consume_memory(offer_from_advertiser_size)
        else:
            offer_from_advertiser, offer_from_advertiser_size = [], 0

        offer_from_scanner = self.cap_records_to_mtu(get_offered_packets(scanner, advertiser, current_time), 2, 9)
        offer_from_scanner_size = len(offer_from_scanner) * 9 + 2
        scanner_offer_time = self.calculate_transmission_time(advertiser, scanner, offer_from_scanner_size)
        self.charge_transmission_energy(scanner, advertiser, scanner_offer_time)
        current_time += scanner_offer_time
        if advertiser.get_available_memory(current_time) >= offer_from_scanner_size:
            advertiser.consume_memory(offer_from_scanner_size)
        else:
            offer_from_scanner, offer_from_scanner_size = [], 0

        return current_time, offer_from_advertiser, offer_from_advertiser_size, offer_from_scanner, offer_from_scanner_size

    def build_direct_requests(self, advertiser, scanner, current_time, offer_from_advertiser, offer_from_advertiser_size,
                              offer_from_scanner, offer_from_scanner_size, prioritize_fewest_tokens):
        """Stage 3 requests: each device frees the memory of the received offer, selects the packets
        to request (see Device.select_packets_to_request) and sends the request (advertiser first).

        A request reserves memory on the receiver until the transmission; one that does not fit is
        treated as empty.
        """
        advertiser.free_memory(offer_from_scanner_size)
        advertiser_request = self.cap_records_to_mtu(
            advertiser.select_packets_to_request(offer_from_scanner, advertiser.get_available_memory(current_time),
                                                 prioritize_fewest_tokens), 2, 6)
        advertiser_request_size = len(advertiser_request) * 6 + 2
        advertiser_request_time = self.calculate_transmission_time(advertiser, scanner, advertiser_request_size)
        self.charge_transmission_energy(advertiser, scanner, advertiser_request_time)
        current_time += advertiser_request_time
        if scanner.get_available_memory(current_time) >= advertiser_request_size:
            scanner.consume_memory(advertiser_request_size)
        else:
            advertiser_request, advertiser_request_size = [], 0

        scanner.free_memory(offer_from_advertiser_size)
        scanner_request = self.cap_records_to_mtu(
            scanner.select_packets_to_request(offer_from_advertiser, scanner.get_available_memory(current_time),
                                              prioritize_fewest_tokens), 2, 6)
        scanner_request_size = len(scanner_request) * 6 + 2
        scanner_request_time = self.calculate_transmission_time(advertiser, scanner, scanner_request_size)
        self.charge_transmission_energy(scanner, advertiser, scanner_request_time)
        current_time += scanner_request_time
        if advertiser.get_available_memory(current_time) >= scanner_request_size:
            advertiser.consume_memory(scanner_request_size)
        else:
            scanner_request, scanner_request_size = [], 0

        return current_time, advertiser_request, advertiser_request_size, scanner_request, scanner_request_size

    def exchange_messages(self, time_start, time_step):
        """Performs all communication starting in [time_start, time_start + time_step).

        For every contact: initial packets, stage 3a (direct individual delivery), stage 3b (direct group
        delivery), spraying and the optimization phase. Whenever the devices go out of range, the
        reserved memory is freed and the contact ends.
        """
        contact_moments = self.get_sorted_contact_moments(time_start, time_start + time_step)

        for contact_moment in contact_moments:
            time_contact_started = contact_moment[0]
            advertiser = contact_moment[2]
            scanner = contact_moment[3]

            # own messages that have just become available enter memory before this contact uses it;
            # packets addressed to the partner are protected from eviction
            advertiser.admit_scheduled_messages(time_contact_started, self.check_eviction_feasibility_before_removing,
                                                protected_address=scanner.address, protected_group_address=scanner.group_address)
            scanner.admit_scheduled_messages(time_contact_started, self.check_eviction_feasibility_before_removing,
                                             protected_address=advertiser.address, protected_group_address=advertiser.group_address)

            # bring the energy up to date before checking has_run_out_of_energy
            self._accrue_baseline_energy(advertiser, time_contact_started)
            self._accrue_baseline_energy(scanner, time_contact_started)

            if self.shut_down_devices_without_energy and (advertiser.has_run_out_of_energy() or scanner.has_run_out_of_energy()):
                self.cleanup_after_communication(time_contact_started, [advertiser, scanner])
                continue

            current_time = time_contact_started
            # initial packets: 6 bytes (address + group_address) from the advertiser, then 6 bytes from the scanner
            advertiser_init_time = self.calculate_transmission_time(advertiser, scanner, 6)
            self.charge_transmission_energy(advertiser, scanner, advertiser_init_time)
            current_time += advertiser_init_time

            scanner_init_time = self.calculate_transmission_time(advertiser, scanner, 6)
            self.charge_transmission_energy(scanner, advertiser, scanner_init_time)
            current_time += scanner_init_time

            # skip the contact if either device is busy with another one
            if not (advertiser.busy_until < time_contact_started and scanner.busy_until < time_contact_started):
                self.cleanup_after_communication(current_time, [advertiser, scanner])
                continue

            advertiser.record_meeting(scanner)
            scanner.record_meeting(advertiser)

            # stage 3a: direct individual delivery (offer -> request -> transmission)
            current_time, offer_from_advertiser, offer_from_advertiser_size, offer_from_scanner, offer_from_scanner_size = \
                self.exchange_direct_offers(advertiser, scanner, current_time,
                                            lambda device, peer, time: device.get_packets_addressed_to(peer.address, time))
            if not self.are_devices_in_range_after_time(advertiser, scanner, current_time - time_start):
                scanner.free_memory(offer_from_advertiser_size)
                advertiser.free_memory(offer_from_scanner_size)
                advertiser.busy_until = current_time
                scanner.busy_until = current_time
                self.cleanup_after_communication(current_time, [advertiser, scanner])
                continue

            current_time, advertiser_request, advertiser_request_size, scanner_request, scanner_request_size = \
                self.build_direct_requests(advertiser, scanner, current_time, offer_from_advertiser, offer_from_advertiser_size,
                                           offer_from_scanner, offer_from_scanner_size, prioritize_fewest_tokens=False)
            if not self.are_devices_in_range_after_time(advertiser, scanner, current_time - time_start):
                scanner.free_memory(advertiser_request_size)
                advertiser.free_memory(scanner_request_size)
                advertiser.busy_until = current_time
                scanner.busy_until = current_time
                self.cleanup_after_communication(current_time, [advertiser, scanner])
                continue

            # the requests already define which packets are sent, so no transfer count is announced
            current_time = self.transmit_direct_packets(advertiser, scanner, scanner_request, advertiser_request,
                                                        current_time, time_start, True)
            scanner.free_memory(advertiser_request_size)
            advertiser.free_memory(scanner_request_size)
            if not self.are_devices_in_range_after_time(advertiser, scanner, current_time - time_start):
                advertiser.busy_until = current_time
                scanner.busy_until = current_time
                self.cleanup_after_communication(current_time, [advertiser, scanner])
                continue

            # stage 3b: direct group delivery (offer -> request -> transmission), fewest tokens first
            current_time, group_offer_from_advertiser, group_offer_from_advertiser_size, group_offer_from_scanner, group_offer_from_scanner_size = \
                self.exchange_direct_offers(advertiser, scanner, current_time,
                                            lambda device, peer, time: device.get_packets_addressed_to_group(peer.group_address, time))
            if not self.are_devices_in_range_after_time(advertiser, scanner, current_time - time_start):
                scanner.free_memory(group_offer_from_advertiser_size)
                advertiser.free_memory(group_offer_from_scanner_size)
                advertiser.busy_until = current_time
                scanner.busy_until = current_time
                self.cleanup_after_communication(current_time, [advertiser, scanner])
                continue

            current_time, advertiser_group_request, advertiser_group_request_size, scanner_group_request, scanner_group_request_size = \
                self.build_direct_requests(advertiser, scanner, current_time, group_offer_from_advertiser, group_offer_from_advertiser_size,
                                           group_offer_from_scanner, group_offer_from_scanner_size, prioritize_fewest_tokens=True)
            if not self.are_devices_in_range_after_time(advertiser, scanner, current_time - time_start):
                scanner.free_memory(advertiser_group_request_size)
                advertiser.free_memory(scanner_group_request_size)
                advertiser.busy_until = current_time
                scanner.busy_until = current_time
                self.cleanup_after_communication(current_time, [advertiser, scanner])
                continue

            current_time = self.transmit_direct_group_packets(advertiser, scanner, scanner_group_request, advertiser_group_request,
                                                              current_time, time_start)
            scanner.free_memory(advertiser_group_request_size)
            advertiser.free_memory(scanner_group_request_size)
            if not self.are_devices_in_range_after_time(advertiser, scanner, current_time - time_start):
                advertiser.busy_until = current_time
                scanner.busy_until = current_time
                self.cleanup_after_communication(current_time, [advertiser, scanner])
                continue

            # spraying: info packets announce the packets with more than one token that are not addressed
            # directly to either device (2-byte header + 9 bytes per packet: sender, size, id)
            advertiser_info_packet_length_in_bytes = self.cap_record_count_to_mtu(
                advertiser.get_info_packet_length(current_time, scanner), 2, 9) * 9 + 2
            advertiser_info_time = self.calculate_transmission_time(advertiser, scanner, advertiser_info_packet_length_in_bytes)
            self.charge_transmission_energy(advertiser, scanner, advertiser_info_time)
            current_time += advertiser_info_time

            scanner_info_packet_length_in_bytes = self.cap_record_count_to_mtu(
                scanner.get_info_packet_length(current_time, advertiser), 2, 9) * 9 + 2
            scanner_info_time = self.calculate_transmission_time(advertiser, scanner, scanner_info_packet_length_in_bytes)
            self.charge_transmission_energy(scanner, advertiser, scanner_info_time)
            current_time += scanner_info_time

            # the simulator knows both sides, so the requests are computed directly; advertiser_request
            # lists the scanner's packets for the advertiser, scanner_request the other way round
            advertiser_request = self.cap_records_to_mtu(
                scanner.prepare_request_for_another_device(advertiser.get_available_memory(current_time), current_time, advertiser),
                2, 6)
            scanner_request = self.cap_records_to_mtu(
                advertiser.prepare_request_for_another_device(scanner.get_available_memory(current_time), current_time, scanner),
                2, 6)

            advertiser_request_len_in_bytes = len(advertiser_request) * 6 + 2
            scanner_request_len_in_bytes = len(scanner_request) * 6 + 2

            # each request is sent by the device that will receive the packets, advertiser first
            advertiser_request_time = self.calculate_transmission_time(advertiser, scanner, advertiser_request_len_in_bytes)
            self.charge_transmission_energy(advertiser, scanner, advertiser_request_time)
            current_time += advertiser_request_time

            scanner_request_time = self.calculate_transmission_time(advertiser, scanner, scanner_request_len_in_bytes)
            self.charge_transmission_energy(scanner, advertiser, scanner_request_time)
            current_time += scanner_request_time

            if not self.are_devices_in_range_after_time(advertiser, scanner, current_time - time_start):
                advertiser.busy_until = current_time
                scanner.busy_until = current_time
                self.cleanup_after_communication(current_time, [advertiser, scanner])
                continue

            if (advertiser.get_available_memory(current_time) >= scanner_info_packet_length_in_bytes + scanner_request_len_in_bytes
                    and scanner.get_available_memory(current_time) >= advertiser_info_packet_length_in_bytes + advertiser_request_len_in_bytes):
                # info packets stay reserved until the end of the contact, requests until the transmission
                advertiser.consume_memory(scanner_info_packet_length_in_bytes + scanner_request_len_in_bytes)
                scanner.consume_memory(advertiser_info_packet_length_in_bytes + advertiser_request_len_in_bytes)

                # spraying splits the tokens: the owner keeps ceil(tokens_amount/2), the copy sent gets floor(tokens_amount/2)
                packets_addressed_to_scanner = copy.deepcopy(scanner_request)
                packets_addressed_to_advertiser = copy.deepcopy(advertiser_request)

                for packet in chain(advertiser_request, scanner_request):
                    packet.tokens_amount = math.ceil(packet.tokens_amount / 2)

                for packet in chain(packets_addressed_to_scanner, packets_addressed_to_advertiser):
                    packet.tokens_amount = math.floor(packet.tokens_amount / 2)

                current_time = self.transmit_direct_packets(advertiser, scanner, packets_addressed_to_scanner,
                                                            packets_addressed_to_advertiser, current_time, time_start, False,
                                                            remove_from_sender=False)

                advertiser.free_memory(scanner_request_len_in_bytes)
                scanner.free_memory(advertiser_request_len_in_bytes)

                if not self.are_devices_in_range_after_time(advertiser, scanner, current_time - time_start):
                    advertiser.free_memory(scanner_info_packet_length_in_bytes)
                    scanner.free_memory(advertiser_info_packet_length_in_bytes)
                    advertiser.busy_until = current_time
                    scanner.busy_until = current_time
                    self.cleanup_after_communication(current_time, [advertiser, scanner])
                    continue

            elif (advertiser.get_available_memory(current_time) < scanner_info_packet_length_in_bytes + scanner_request_len_in_bytes or
                  scanner.get_available_memory(current_time) < advertiser_info_packet_length_in_bytes + advertiser_request_len_in_bytes or
                  not self.are_devices_in_range_after_time(advertiser, scanner, current_time - time_start)):
                # nothing has been reserved in this branch
                advertiser.busy_until = current_time
                scanner.busy_until = current_time
                self.cleanup_after_communication(current_time, [advertiser, scanner])
                continue

            # optimization phase: exchange of last-met buffers, then hand over of one-token packets
            if self.enable_optimization_phase:
                # not capped to the MTU - the buffer sizes are chosen so that the packet fits
                advertiser_optimizing_packet_size = (len(advertiser.last_met_devices) + len(
                    advertiser.last_met_groups)) * 3 + 7  # 3 bytes per record, 7-byte header
                scanner_optimizing_packet_size = (len(scanner.last_met_devices) + len(scanner.last_met_groups)) * 3 + 7

                advertiser_optimizing_time = self.calculate_transmission_time(advertiser, scanner, advertiser_optimizing_packet_size)
                self.charge_transmission_energy(advertiser, scanner, advertiser_optimizing_time)
                current_time += advertiser_optimizing_time

                scanner_optimizing_time = self.calculate_transmission_time(advertiser, scanner, scanner_optimizing_packet_size)
                self.charge_transmission_energy(scanner, advertiser, scanner_optimizing_time)
                current_time += scanner_optimizing_time

                if not self.are_devices_in_range_after_time(advertiser, scanner, current_time - time_start):
                    advertiser.busy_until = current_time
                    scanner.busy_until = current_time
                    self.cleanup_after_communication(current_time, [advertiser, scanner])
                    continue

                if (advertiser.get_available_memory(current_time) >= scanner_optimizing_packet_size
                        and scanner.get_available_memory(current_time) >= advertiser_optimizing_packet_size):
                    advertiser.consume_memory(scanner_optimizing_packet_size)
                    scanner.consume_memory(advertiser_optimizing_packet_size)

                    # info packets announcing one-token packets only
                    advertiser_one_token_info_packet_length_in_bytes = self.cap_record_count_to_mtu(
                        advertiser.get_one_token_info_packet_length(current_time, scanner), 2, 9) * 9 + 2
                    advertiser_one_token_info_time = self.calculate_transmission_time(
                        advertiser, scanner, advertiser_one_token_info_packet_length_in_bytes)
                    self.charge_transmission_energy(advertiser, scanner, advertiser_one_token_info_time)
                    current_time += advertiser_one_token_info_time

                    scanner_one_token_info_packet_length_in_bytes = self.cap_record_count_to_mtu(
                        scanner.get_one_token_info_packet_length(current_time, advertiser), 2, 9) * 9 + 2
                    scanner_one_token_info_time = self.calculate_transmission_time(advertiser, scanner, scanner_one_token_info_packet_length_in_bytes)
                    self.charge_transmission_energy(scanner, advertiser, scanner_one_token_info_time)
                    current_time += scanner_one_token_info_time

                    if not self.are_devices_in_range_after_time(advertiser, scanner, current_time - time_start):
                        advertiser.free_memory(scanner_optimizing_packet_size)
                        scanner.free_memory(advertiser_optimizing_packet_size)
                        advertiser.busy_until = current_time
                        scanner.busy_until = current_time
                        self.cleanup_after_communication(current_time, [advertiser, scanner])
                        continue

                    if (advertiser.get_available_memory(current_time) >= scanner_one_token_info_packet_length_in_bytes
                            and scanner.get_available_memory(current_time) >= advertiser_one_token_info_packet_length_in_bytes):
                        advertiser.consume_memory(scanner_one_token_info_packet_length_in_bytes)
                        scanner.consume_memory(advertiser_one_token_info_packet_length_in_bytes)

                        # each device decides unilaterally which one-token packets to hand over
                        # (see Device.get_one_token_packets)
                        advertiser_one_token_packets = advertiser.get_one_token_packets(
                            current_time, scanner, self.use_buffer_occupancy_in_one_token_ratio)
                        scanner_one_token_packets = scanner.get_one_token_packets(
                            current_time, advertiser, self.use_buffer_occupancy_in_one_token_ratio)

                        current_time = self.announce_transfer_count(advertiser, scanner, current_time)
                        current_time = self.transmit_direct_packets(advertiser, scanner, advertiser_one_token_packets,
                                                                    scanner_one_token_packets, current_time, time_start, False)

                        advertiser.free_memory(scanner_one_token_info_packet_length_in_bytes)
                        scanner.free_memory(advertiser_one_token_info_packet_length_in_bytes)

                    advertiser.free_memory(scanner_optimizing_packet_size)
                    scanner.free_memory(advertiser_optimizing_packet_size)

            # free the spraying info packets
            advertiser.free_memory(scanner_info_packet_length_in_bytes)
            scanner.free_memory(advertiser_info_packet_length_in_bytes)

            # both devices stay busy until the end of this communication
            advertiser.busy_until = current_time
            scanner.busy_until = current_time
            self.cleanup_after_communication(current_time, [advertiser, scanner])
